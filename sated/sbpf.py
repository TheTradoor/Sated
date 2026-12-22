"""Lower a checked Sated function to a Solana sBPF v3 program with a fixed word ABI."""
from dataclasses import replace
import os
import shutil
from pathlib import Path
import subprocess
import tempfile

from .native import Emitter
from .native_values import c_symbol, ctype, declarations
from .native_wide import WIDE_SCALARS, c_integer
from .sbpf_dispatch import balanced_cases, bounded_arms, fits_call_budget, small_arm
from .sbpf_returns import (bounded_word_ranges, branched_boolean_stores,
                           constant_terminal_tails,
                           direct_boolean_stores, direct_stack_offsets, inclusive_clamps, local_returns,
                           preferred_selector_fallbacks,
                           record_result_returns, reuse_dead_add_operand,
                           saturating_boolean_stores)
from .sbpf_division import WIDE_DIVISION
from .runtime import CALL_BUDGET
from .syntax import MAX_INTEGER, SatedError

LINKER_SCRIPT = """
PHDRS { rodata PT_LOAD FLAGS(4); text PT_LOAD FLAGS(1); }
SECTIONS {
  . = 0;
  .rodata : { QUAD(0); *(.rodata*) *(.data.rel.ro*) . = ALIGN(8); } :rodata
  . = 0x100000000;
  .text : { *(.text*) } :text
  /DISCARD/ : { *(.eh_frame*) *(.dynamic*) *(.dynsym*) *(.dynstr*) *(.rel.*) *(.gnu.hash*) *(.hash*) *(.comment*) }
}
"""

# v2 uses section-based loading and needs its .text section headers.
V2_LINKER_SCRIPT = """
PHDRS { text PT_LOAD FLAGS(5); }
SECTIONS {
  . = SIZEOF_HEADERS;
  .text : { *(.text*) } :text
  .rodata : { *(.rodata*) *(.data.rel.ro*) } :text
  /DISCARD/ : { *(.dynamic*) *(.hash*) *(.gnu.hash*) *(.dynsym*) *(.dynstr*) *(.rel.*) *(.comment*) *(.eh_frame*) }
}
"""

CONTEXT = """
typedef struct { int remaining, status, result, boolean; } SatedContext;
static inline int sated_error(SatedContext *ctx, int code, const char *file,
                              int line, int col, const char *message) {
    ctx->status = code;
    return 0;
}
static inline void sated_save_wide(SatedContext *ctx, SatedU128 value) {}
static inline int sated_div(int a, int b) { return a / b; }
static inline int sated_rem(int a, int b) { return a % b; }
"""


def word_muldiv_operands(node):
    """Match ((wide(a) * wide(b) [+ wide(bias)]) / wide(d)).u64."""
    def widened_word(value):
        return (value.kind == "cast" and value.ty == "u128"
                and value.children[0].ty in ("u8", "u16", "u64"))

    if node.kind != "cast" or node.ty != "u64":
        return None
    quotient = node.children[0]
    if quotient.kind != "binary" or quotient.at.text != "/":
        return None
    product, divisor = quotient.children
    if not widened_word(divisor):
        return None
    bias = None
    strict = product.kind == "binary" and product.at.text == "-"
    if strict:
        product, decrement = product.children
        if decrement.kind != "literal" or decrement.at.text != "1u128":
            return None
    if not strict and product.kind == "binary" and product.at.text == "+":
        product, addend = product.children
        if not widened_word(addend):
            return None
        bias = addend.children[0]
    if product.kind != "binary" or product.at.text != "*" or not all(map(widened_word, product.children)):
        return None
    a, b = product.children
    return a.children[0], b.children[0], bias, divisor.children[0], strict


def word_saturating_operands(node):
    """Match if a > UINT64_MAX-b then UINT64_MAX else a+b for word names."""
    if node.kind != "if" or node.ty != "u64":
        return None
    condition, saturated, addition = node.children
    if condition.kind != "binary" or condition.at.text != ">":
        return None
    value, available = condition.children
    if value.kind != "name" or value.ty != "u64":
        return None
    if available.kind != "binary" or available.at.text != "-":
        return None
    maximum, increment = available.children
    if (maximum.kind != "literal" or int(maximum.at.text.partition("u")[0]) != MAX_INTEGER["u64"]
            or increment.kind != "name" or increment.ty != "u64"):
        return None
    if (saturated.kind != "literal"
            or int(saturated.at.text.partition("u")[0]) != MAX_INTEGER["u64"]):
        return None
    if addition.kind != "binary" or addition.at.text != "+":
        return None
    left, right = addition.children
    if (left.kind, left.at.text, right.kind, right.at.text) != (
            "name", value.at.text, "name", increment.at.text):
        return None
    return value, increment


def word_saturating_sub_operands(node):
    """Match if b < a then a-b else 0 for stable unsigned words."""
    def stable_word(value):
        if value.kind == "name":
            return ("name", value.at.text)
        if value.kind == "field":
            owner = stable_word(value.children[0])
            return (None if owner is None or value.ty != "u64"
                    else ("field", value.at.text, owner))
        return None

    if node.kind != "if" or node.ty != "u64":
        return None
    condition, difference, zero = node.children
    if condition.kind != "binary" or condition.at.text != "<":
        return None
    decrement, value = condition.children
    value_key, decrement_key = stable_word(value), stable_word(decrement)
    if (value.ty != "u64" or decrement.ty != "u64"
            or value_key is None or decrement_key is None):
        return None
    if difference.kind != "binary" or difference.at.text != "-":
        return None
    left, right = difference.children
    if stable_word(left) != value_key or stable_word(right) != decrement_key:
        return None
    if zero.kind != "literal" or int(zero.at.text.partition("u")[0]) != 0:
        return None
    return value, decrement


class SbpfEmitter(Emitter):
    def expr(self, node):
        if node.kind == "binary" and node.ty == "u64" and node.at.text == "*":
            left, right = (self.expr(child) for child in node.children)
            result = self.temp(f"sated_checked_word_product({left}, {right}, &ctx->status)", "u64")
            self.write(f"if (ctx->status) return {self.zero};")
            return result
        operands = word_muldiv_operands(node)
        if operands is None:
            return super().expr(node)
        # Evaluate each source operand in order, including any calls and faults.
        a, b, bias, d, strict = operands
        left, right = self.expr(a), self.expr(b)
        addend = self.expr(bias) if bias is not None else "0"
        if strict:
            # a*b-1 = (a-1)*b + (b-1) for nonzero factors. Preserve the
            # subtraction fault before evaluating the source divisor.
            self.fail(f"!{left} || !{right}", node.at, "u128 underflow")
            left, addend = f"({left} - 1)", f"({right} - 1)"
        divisor = self.expr(d)
        result = self.temp(f"sated_muldiv_word({left}, {right}, {addend}, {divisor}, &ctx->status)", "u64")
        self.write(f"if (ctx->status) return {self.zero};")
        return result


def guarded_word_ratio(node):
    """Use the v2 wide product for both arms of a guarded word ratio."""
    if node.kind != "if" or node.ty != "u64":
        return None
    guard, narrow, wide = node.children
    operands = word_muldiv_operands(wide)
    if (not operands or operands[2] is not None or operands[4]
            or guard.kind != "binary" or guard.at.text != "&&"
            or narrow.kind != "binary" or narrow.at.text != "/"):
        return None
    product, divisor = narrow.children
    if product.kind != "binary" or product.at.text != "*":
        return None

    def key(expr):
        # Subtraction can reject. Both arms evaluate the same ordered operands,
        # including this subtraction, and the sBPF failure result is identical.
        if expr.kind in ("name", "literal"):
            return expr.kind, expr.ty, expr.at.text
        if expr.kind == "field" or (expr.kind == "binary" and expr.at.text == "-"):
            children = tuple(key(child) for child in expr.children)
            if None not in children:
                return expr.kind, expr.ty, expr.at.text, children
        return None

    factors = product.children
    narrow_args = [key(x) for x in (*factors, divisor)]
    if None in narrow_args or narrow_args != [key(operands[i]) for i in (0, 1, 3)]:
        return None
    bound = 1
    for check, factor in zip(guard.children, factors, strict=True):
        if check.kind != "binary" or check.at.text != "<=":
            return None
        value, maximum = check.children
        if (factor.ty != "u64" or maximum.kind != "literal" or maximum.ty != "u64"
                or key(value) != key(factor)):
            return None
        bound *= int(maximum.at.text.partition("u")[0])
    return wide if bound <= MAX_INTEGER["u64"] else None


def paired_ratio_operands(node):
    """Two unbiased word ratios over the same already-evaluated factor and divisor."""
    if node.kind != "record" or len(node.children) != 2:
        return None
    operands = []
    for field in node.children:
        ratio = word_muldiv_operands(guarded_word_ratio(field) or field)
        if not ratio or ratio[2] is not None or ratio[4]:
            return None
        left, right, _, divisor, _ = ratio
        if any(x.kind != "name" or x.ty != "u64" for x in (left, right, divisor)):
            return None
        operands.append((left.at.text, right.at.text, divisor.at.text))
    (a, b, d), (other, c, second_divisor) = operands
    if a == other and d == second_divisor:
        return a, b, c, d
    return None


class SbpfV2Emitter(SbpfEmitter):
    def __init__(self, types, returns="u8", *, metered=True, word_flags=(), outlined=False):
        super().__init__(types, returns, metered=metered)
        self.word_flags = frozenset(word_flags)
        self.outlined = outlined

    def begin_fold(self, count, index, bound):
        if self.outlined and count.kind == "literal" and 2 <= int(count.at.text.partition("u")[0]) <= 16:
            self.write("#pragma clang loop unroll_count(2)")
        super().begin_fold(count, index, bound)

    def expr(self, node):
        pair = paired_ratio_operands(node)
        if pair:
            args = ", ".join(f"v_{name}" for name in pair)
            first, second = self.types[node.ty].fields
            result = self.temp(ty=node.ty)
            self.write(f"{result}.f_{first} = sated_proportions({args}, &{result}.f_{second}, &ctx->status);")
            self.write(f"if (ctx->status) return {self.zero};")
            return result
        if node.kind == "call" and node.at.text in self.word_flags:
            terms = direct_conjunction_terms(node.children[0])
            if terms is not None and len(terms) >= 2:
                result = self.temp(ty=node.ty)
                denied = f"sated_bool_denied_{self.counter}"
                complete = f"sated_bool_complete_{self.counter}"
                for term in terms:
                    self.write(f"if (!({term})) goto {denied};")
                self.write(f'__asm__ volatile ("mov64 %0, 1" : "=r"({result}));')
                self.write(f"goto {complete};")
                self.write(f"{denied}:")
                self.write(f'__asm__ volatile ("mov64 %0, 0" : "=r"({result}));')
                self.write(f"{complete}:;")
                return result
        ratio = guarded_word_ratio(node)
        if ratio is not None:
            return super().expr(ratio)
        saturated_sub = word_saturating_sub_operands(node)
        if saturated_sub is not None:
            value, decrement = (self.expr(child) for child in saturated_sub)
            return self.temp(f"sated_word_saturating_sub({value}, {decrement})", "u64")
        saturated = word_saturating_operands(node)
        if saturated is not None:
            left, right = (self.expr(child) for child in saturated)
            return self.temp(f"sated_word_saturating_add({left}, {right})", "u64")
        if node.kind == "binary" and node.ty == "u64" and node.at.text == "+":
            left, right = (self.expr(child) for child in node.children)
            result = self.temp(ty="u64")
            self.fail(f"sated_word_add_carry({left}, {right}, &{result})", node.at, "u64 overflow")
            return result
        return super().expr(node)

    def fail(self, condition, at, message, status=1):
        super().fail(f"__builtin_expect(!!({condition}), 0)", at, message, status)


def direct_boolean_expression(node):
    """Keep a side-effect-free word predicate as one short-circuit C expression."""
    if node.kind == "literal" and node.ty == "bool":
        return "1" if node.at.text == "true" else "0"
    if node.kind == "name" and node.ty == "bool":
        return f"v_{node.at.text}"
    if node.kind == "unary" and node.at.text == "!":
        value = direct_boolean_expression(node.children[0])
        return None if value is None else f"!({value})"
    if node.kind != "binary":
        return None
    if node.at.text in ("&&", "||"):
        values = [direct_boolean_expression(child) for child in node.children]
        if None in values:
            return None
        operator = " && " if node.at.text == "&&" else " || "
        return "(" + operator.join(values) + ")"
    if node.at.text not in ("==", "!=", "<", "<=", ">", ">="):
        return None

    def word(child):
        if child.kind == "name" and child.ty in ("u16", "u64", "u128"):
            return f"v_{child.at.text}"
        if child.kind == "literal" and child.ty in ("u16", "u64", "u128"):
            return c_integer(int(child.at.text.partition("u")[0]), child.ty)
        if (child.kind == "field" and child.children[0].kind == "name"
                and child.ty in ("u16", "u64", "u128")):
            return f"v_{child.children[0].at.text}.f_{child.at.text}"
        return None

    left, right = (word(child) for child in node.children)
    if left is None or right is None:
        return None
    return f"({left} {node.at.text} {right})"


def direct_conjunction_terms(node):
    """Return ordered, non-faulting comparisons from a short-circuit conjunction."""
    if node.kind == "binary" and node.at.text == "&&":
        left = direct_conjunction_terms(node.children[0])
        right = direct_conjunction_terms(node.children[1])
        return None if left is None or right is None else left + right
    expression = direct_boolean_expression(node)
    return None if expression is None else (expression,)


def boolean_word_helpers(functions):
    """Find pure helpers that convert one Boolean to the u64 values one and zero."""
    helpers = set()
    for fn in functions.values():
        if (len(fn.params) != 1 or fn.params[0][1] != "bool" or fn.returns != "u64"
                or fn.requires or fn.locals or fn.ensures or fn.body.kind != "if"):
            continue
        condition, yes, no = fn.body.children
        if (condition.kind == "name" and condition.at.text == fn.params[0][0].text
                and yes.kind == no.kind == "literal"
                and yes.at.text == "1u64" and no.at.text == "0u64"):
            helpers.add(fn.name.text)
    return helpers


def abi_fields(functions, ty, at):
    if ty in ("u64", "u128"):
        return [(None, ty)]
    schema = functions.types.get(ty)
    if schema and schema.kind == "record" and all(t in ("u64", "u128") for t in schema.fields.values()):
        return list(schema.fields.items())
    raise SatedError("sBPF ABI expects u64, u128 or flat records of these integers", at)


def emit_sbpf(functions, entry, *, version=3, first_tag=None, leaf_tag=None,
              subtree_tags=(), outline_scalar=None, solana_entry_r0=False):
    inputs = [abi_fields(functions, ty, token) for token, ty in entry.params]
    outputs = abi_fields(functions, entry.returns, entry.name)
    reachable = {}
    types = {}

    def include_type(ty, at):
        if ty in MAX_INTEGER or ty == "bool" or ty in types:
            return
        schema = functions.types.get(ty)
        if schema is None:
            raise SatedError(f"sBPF does not support '{ty}'", at)
        for field_type in schema.fields.values():
            include_type(field_type, at)
        types[ty] = schema

    def visit(node):
        include_type(node.ty, node.at)
        if node.kind == "call":
            include_function(functions[node.at.text])
        for child in node.children:
            visit(child)

    def include_function(fn):
        if fn.name.text in reachable:
            return
        for token, ty in fn.params:
            include_type(ty, token)
        for expr in (*fn.requires, *fn.ensures, *(e for _, e in fn.locals), fn.body):
            visit(expr)
        reachable[fn.name.text] = fn

    include_function(entry)
    if outline_scalar is not None:
        helper = reachable.get(outline_scalar)
        if (version != 2 or helper is None or helper is entry or helper.returns != "u64"
                or len(helper.params) > 4 or any(ty != "u64" for _, ty in helper.params)):
            raise SatedError("--outline-scalar needs a reachable sBPF v2 helper returning u64 "
                             "with at most four u64 parameters", entry.name)
    emitter = SbpfV2Emitter if version == 2 else SbpfEmitter
    emitter_options = ({"word_flags": boolean_word_helpers(functions)} if version == 2 else {})
    metered = not fits_call_budget(functions, entry)
    parts = [WIDE_SCALARS, WIDE_DIVISION, CONTEXT, declarations(types, printing=False)]
    if version == 2:
        parts.insert(0, "#define SATED_SBPF_V2 1")
    parts.append("""
static __attribute__((always_inline)) inline uint64_t sated_reject(void) {
#if SATED_SBPF_V2
    // Keep the ABI failure value off the successful path through the dispatcher.
    uint64_t error;
    __asm__ volatile ("mov64 %0, 1" : "=r"(error));
    return error;
#else
    return 1;
#endif
}
""")
    for fn in reachable.values():
        if fn is entry:
            continue
        attribute = ("__attribute__((noinline))" if fn.name.text == outline_scalar
                     else "__attribute__((always_inline)) inline")
        options = dict(emitter_options, outlined=fn.name.text == outline_scalar) if version == 2 else emitter_options
        parts.append(f"static {attribute} "
                     + emitter(types, fn.returns, metered=metered, **options).function(fn))

    # Solana's aligned loader ABI reserves 10,240 growth bytes after account data.
    # The validated lengths below make all following offsets independent of instruction contents.
    def width(fields):
        return sum(2 if ty == "u128" else 1 for _, ty in fields)

    out_words = width(outputs)
    size_at = 12 + out_words + 10240 // 8 + 1
    first = size_at + 1
    words = sum(map(width, inputs))
    pid = first + words
    args = ["&ctx"]
    offset = first
    word_at = {}
    for (token, ty), fields in zip(entry.params, inputs):
        values = []
        for field, field_type in fields:
            value = f"buf[{offset}]"
            offset += 1
            if field_type == "u128":
                value = f"(((SatedU128)buf[{offset}] << 64) | {value})"
                offset += 1
            else:
                word_at[token.text, field] = value
            values.append(value)
        args.append(values[0] if fields[0][0] is None else f"({ctype(ty)}){{{', '.join(values)}}}")

    def emit_path(name, body, attribute, *, admitted=False):
        # Keep all Sated contracts, local evaluation and budget accounting in each path.
        path = replace(entry, name=replace(entry.name, text="::" + name), body=body,
                       requires=() if admitted else entry.requires)
        parts.append("static __attribute__((always_inline)) inline "
                     + emitter(types, path.returns, metered=metered, **emitter_options).function(path))
        code = [f"static __attribute__(({attribute})) uint64_t {name}(uint64_t *buf) {{",
                f"  SatedContext ctx = {{.remaining = {CALL_BUDGET}}};",
                f"  {ctype(path.returns)} result = sated_fn_{c_symbol(path.name.text)}({', '.join(args)});",
                "  if (ctx.status) return sated_reject();"]
        index = 12
        for field, field_type in outputs:
            value = f"result.f_{field}" if field is not None else "result"
            code.append(f"  buf[{index}] = (uint64_t){value};")
            index += 1
            if field_type == "u128":
                code.append(f"  buf[{index}] = (uint64_t)({value} >> 64);")
                index += 1
        parts.append("\n".join(code + ["  return 0;", "}"]))

    # Outline the fallback of a word-tag dispatch. On a register-constrained VM this
    # keeps the first branch from paying for spills and reloads used only in other arms.
    condition = None
    if entry.body.kind == "if" and not entry.locals:
        test, yes, no = entry.body.children
        if test.at.text == "==" and test.children[1].kind == "literal":
            lhs, rhs = test.children
            if lhs.kind == "name":
                word = word_at.get((lhs.at.text, None))
            elif lhs.kind == "field" and lhs.children[0].kind == "name":
                word = word_at.get((lhs.children[0].at.text, lhs.at.text))
            else:
                word = None
            if word and rhs.ty == "u64":
                condition = f"{word} == UINT64_C({int(rhs.at.text.partition('u')[0])})"
    plan = bounded_arms(entry, word_at)
    if solana_entry_r0 and (version != 2 or plan is None):
        raise SatedError("--solana-entry-r0 requires a bounded sBPF v2 dispatcher", entry.name)
    if first_tag is not None and (plan is None or first_tag not in plan[2]):
        raise SatedError("--first-tag requires a tag in the bounded dispatch range", entry.name)
    if leaf_tag is not None and (plan is None or leaf_tag not in plan[2]):
        raise SatedError("--leaf-tag requires a non-leading tag in the bounded dispatch range", entry.name)
    if len(set(subtree_tags)) != len(subtree_tags):
        raise SatedError("--subtree-tag values must be distinct", entry.name)
    if subtree_tags and (plan is None or any(tag not in plan[2] for tag in subtree_tags)):
        raise SatedError("--subtree-tag requires a non-leading tag in the bounded dispatch range", entry.name)
    # A Solana loader serializes flags as 0/1. A packed test of duplicate
    # marker and writable byte costs less in a large bounded dispatcher.
    metadata = ("(buf[1] & UINT64_C(0x00ff00ff)) != UINT64_C(0x000100ff)" if plan else
                "((const unsigned char *)buf)[8] != 255 || !((const unsigned char *)buf)[10]")
    if plan and version == 2:
        parts.append("""
static __attribute__((always_inline)) inline int sated_invalid_account_flags(uint64_t flags) {
    if (__builtin_expect(flags == UINT64_C(0x000100ff), 1)) return 0;
    // Keep the exact-word shortcut ahead of the mask. Other signer, executable
    // and padding bits retain the same admission rule as the packed check.
    __asm__("" : "+r"(flags));
    return (flags & UINT64_C(0x00ff00ff)) != UINT64_C(0x000100ff);
}
""")
        metadata = "sated_invalid_account_flags(buf[1])"
    lines = ["uint64_t entrypoint(uint64_t *buf) {",
             f"  if (buf[0] != 1 || {metadata} || buf[11] != {8*out_words}) return sated_reject();",
             f"  if (buf[{size_at}] != {8*words}) return sated_reject();",
             f"  for (int j = 0; j < 4; ++j) if (buf[6+j] != buf[{pid}+j]) return sated_reject();"]
    if solana_entry_r0:
        # Agave creates a fresh zeroed register file before invoking a program.
        # Bind the initial value and order all buffer accesses after the capture.
        lines[1:1] = ['  register uint64_t success __asm__("r0");',
                      '  __asm__ volatile ("# sated entry value %0" : "=r"(success), "+r"(buf) : : "memory");']
    if plan:
        parts.insert(0, "#define SATED_SHARED_RATIOS 1")
        word, hot, arms = plan
        if first_tag is not None:
            hot = first_tag
        if leaf_tag == hot:
            raise SatedError("--leaf-tag must differ from the leading dispatch tag", entry.name)
        if hot in subtree_tags:
            raise SatedError("--subtree-tag must differ from the leading dispatch tag", entry.name)
        names = {}
        cold = []
        for tag, arm in arms.items():
            key = id(arm)
            if key not in names:
                names[key] = f"sated_arm_{tag}"
                inline = arm is arms[hot] or small_arm(functions[arm.at.text], limit=160 if version == 2 else 90)
                emit_path(names[key], arm, "always_inline" if inline else "noinline,minsize", admitted=True)
            if tag != hot:
                cold.append((tag, names[key]))
        root_pivot = (min(arms) + max(arms) + 1) // 2 if version == 2 else None
        parts.append("static __attribute__((always_inline)) inline uint64_t sated_dispatch_rest(uint64_t *buf) {\n  "
                     + balanced_cases(word, cold, hot, leaf_tag=leaf_tag,
                                      root_pivot=root_pivot, subtree_tags=tuple(subtree_tags)) + "\n}")
        hot_call = f"{names[id(arms[hot])]}(buf)"
        hot_return = (f"{{ uint64_t result = {hot_call}; return result ? result : success; }}"
                      if solana_entry_r0 else f"return {hot_call};")
        lines.append(f"  if ({word} == UINT64_C({hot})) {hot_return}")
        lines.append("  return sated_dispatch_rest(buf);")
    elif condition:
        emit_path("sated_path_first", yes, "always_inline")
        emit_path("sated_path_rest", no, "noinline")
        lines.append(f"  if ({condition}) return sated_path_first(buf);")
        lines.append("  return sated_path_rest(buf);")
    else:
        emit_path("sated_path_entry", entry.body, "always_inline")
        lines.append("  return sated_path_entry(buf);")
    parts.extend(["\n".join(lines + ["}"]), ""])
    return "\n".join(parts)


def check_entry_capture(assembly):
    """Reject an entry prologue that could overwrite the loader-provided register."""
    in_entry = False
    for line in assembly.splitlines():
        if not in_entry:
            in_entry = line.partition("#")[0].strip() == "entrypoint:"
        elif line.strip() == "# sated entry value r0":
            return
        elif line.partition("#")[0].strip():
            break
    raise SatedError("cannot verify r0 capture at the first instruction of entrypoint")


def link_sbpf(source, root, work, *, symbol_map=False, version=3, return_limit=0, solana_entry_r0=False):
    """Link the tracing ELF with section headers and the stripped deployment ELF."""
    if solana_entry_r0 and (version != 2 or not return_limit):
        raise SatedError("--solana-entry-r0 requires sBPF v2 and a nonzero --return-limit")
    llvm = root / "llvm"
    clang = llvm / "bin/clang"
    target = f"sbpfv{version}"
    libs = list((root / f"rust/lib/rustlib/{target}-solana-solana/lib").glob("libcompiler_builtins-*.rlib"))
    if not clang.is_file() or len(libs) != 1:
        raise SatedError("sBPF build needs Anza platform-tools v1.57 via --platform-tools or SATED_PLATFORM_TOOLS")
    (work / "program.c").write_text(source)
    (work / "program.ld").write_text(V2_LINKER_SCRIPT if version == 2 else LINKER_SCRIPT)
    cpu = [clang, "-target", target, f"-mcpu=v{version}"]
    compile_flags = [*cpu, "-O2", "-ffreestanding", "-fno-builtin", "-fno-jump-tables",
                     "-ffunction-sections", "-fdata-sections"]
    if version == 2:
        # Keep mode-specific calculations and stores on their branches. Allow
        # short tails to be duplicated to save transfers on this metered VM.
        compile_flags.extend(["-mllvm", "-simplifycfg-hoist-common=false",
                              "-mllvm", "-simplifycfg-sink-common=false",
                              "-mllvm", "-tail-dup-size=8"])
    compile_object = [*compile_flags, "-c", "program.c", "-o", "program.o"]
    if return_limit:
        compile_asm = [*compile_flags, "-S", "program.c", "-o", "program.s"]
        if subprocess.run(compile_asm, cwd=work).returncode:
            raise SatedError("sBPF assembly generation failed")
        path = work / "program.s"
        assembly = local_returns(path.read_text(), return_limit)
        if version == 2:
            assembly = preferred_selector_fallbacks(assembly)
            assembly = record_result_returns(assembly)
            assembly = constant_terminal_tails(assembly)
            assembly = bounded_word_ranges(assembly)
            assembly = saturating_boolean_stores(assembly)
            assembly = direct_boolean_stores(assembly)
            assembly = branched_boolean_stores(assembly)
            assembly = reuse_dead_add_operand(assembly)
            assembly = inclusive_clamps(direct_stack_offsets(assembly))
        if solana_entry_r0:
            check_entry_capture(assembly)
        path.write_text(assembly)
        compile_object = [*cpu, "-c", "program.s", "-o", "program.o"]
    commands = [
        compile_object,
        [llvm / "bin/ld.lld", "--no-undefined", "-z", "notext", "-shared", "-Bsymbolic", "--entry",
         "entrypoint", "-T", "program.ld", "--gc-sections", "--strip-all",
         *(["-Map=link.map"] if symbol_map else []), "-L", llvm / "lib" / target,
         "-o", "full.so", "program.o", "-lc", libs[0]],
    ]
    if version == 3:
        commands.append([llvm / "bin/llvm-objcopy", "--strip-sections", "full.so", "program.so"])
    for command in commands:
        result = subprocess.run(command, cwd=work)
        if result.returncode:
            raise SatedError(f"{command[0].name} failed (exit {result.returncode})")

    if version == 2:
        shutil.copyfile(work / "full.so", work / "program.so")


def build_sbpf(functions, entry, output, platform, *, version=3, first_tag=None,
               leaf_tag=None, subtree_tags=(), return_limit=0, outline_scalar=None, solana_entry_r0=False):
    if any(output.resolve() == source or (output.exists() and output.samefile(source))
           for source in functions.sources):
        raise SatedError("choose an output different from the source file")
    source = emit_sbpf(functions, entry, version=version, first_tag=first_tag,
                       leaf_tag=leaf_tag, subtree_tags=subtree_tags, outline_scalar=outline_scalar,
                       solana_entry_r0=solana_entry_r0)
    root = Path(platform or os.environ.get("SATED_PLATFORM_TOOLS", "")).resolve()
    with tempfile.TemporaryDirectory(prefix=".sated-sbpf-", dir=output.parent) as tmp:
        work = Path(tmp).resolve()
        link_sbpf(source, root, work, version=version, return_limit=return_limit,
                  solana_entry_r0=solana_entry_r0)
        os.replace(work / "program.so", output)
