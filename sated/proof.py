"""Translate acyclic Sated functions and their contracts for the pinned Lean kernel."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .runtime import CALL_BUDGET, DOMAINS, Excluded, Fault, Limit, Machine, PostconditionFault, display, input_count
from .syntax import MAX_INTEGER, MAX_TEXT_BYTES, SatedError

LEAN_VERSION = "4.19.0"
LEAN_COMMIT = "6caaee842e9495688c1567e78c0e68dbb96942aa"


@dataclass(frozen=True)
class Term:
    value: str
    safe: str = "True"
    calls: str = "0"


PROOF_INPUTS = {*DOMAINS, "text"}


def lean_literal(value):
    if not isinstance(value, str):
        return display(value)
    # Lean 4.19 accepts four-digit Unicode escapes and raw non-BMP scalar values.
    parts = []
    for ch in value:
        if ch in ('"', "\\"):
            parts.append("\\" + ch)
        elif not ch.isprintable() and ord(ch) <= 0xffff:
            parts.append(f"\\u{ord(ch):04x}")
        else:
            parts.append(ch)
    return '"' + "".join(parts) + '"'


def lean_type(functions, ty, at):
    if ty == "bool":
        return "Bool"
    if ty == "text":
        return "String"
    if ty in MAX_INTEGER:
        return "Nat"
    schema = functions.types.get(ty)
    if schema and schema.kind == "variant" and all(t in PROOF_INPUTS for t in schema.fields.values()):
        return "(Nat × Nat × String)" if "text" in schema.fields.values() else "(Nat × Nat)"
    raise Limit(f"INCONCLUSIVE: unsupported proof type '{ty}'; "
                "expected a scalar, text, or a variant carrying those types", at)


def call_sum(parts):
    return " + ".join(count for count in parts if count != "0") or "0"


class Translation:
    def __init__(self, functions, helpers):
        self.functions = functions
        self.helpers = helpers
        self.lines = []
        self.names = {}

    def bind(self, ty, expression):
        name = f"v{len(self.lines)}"
        self.lines.append(f"  let {name} : {ty} := {expression}")
        return name

    def call(self, node):
        op = node.at.text
        fn = self.functions[op]
        ty = lean_type(self.functions, fn.returns, fn.name)
        if op not in self.helpers:
            helper = Translation(self.functions, self.helpers)
            binders = helper.parameters(fn)
            result, admitted, pre_safe = helper.function(fn)
            name = f"callee{len(self.helpers)}"
            value = f"decide {result.value}" if fn.returns == "bool" else result.value
            definition = [f"-- Sated function {fn.name.spelling}",
                          f"def {name} {' '.join(binders)} : CallResult {ty} :=",
                          *helper.lines,
                          f"  ⟨{value}, {pre_safe} ∧ {admitted} ∧ {result.safe}, {result.calls}⟩"]
            self.helpers[op] = name, definition
        name, _ = self.helpers[op]
        args = [self.expression(child) for child in node.children]
        actuals = [f"(decide {a.value})" if ty == "bool" else a.value
                   for a, (_, ty) in zip(args, fn.params)]
        call = self.bind(f"CallResult {ty}", " ".join([name, *actuals]))
        value = f"({call}.value = true)" if fn.returns == "bool" else f"{call}.value"
        safe = self.bind("Prop", " ∧ ".join([*(a.safe for a in args), f"{call}.valid"]))
        count = call_sum([*(a.calls for a in args), f"{call}.calls"])
        return Term(value, safe, count)

    def variant(self, node):
        child, = node.children
        constructing = node.kind == "variant"
        owner = node.ty if constructing else child.ty
        ty = lean_type(self.functions, owner, node.at)
        fields = self.functions.types[owner].fields
        tag = node.at.text.removeprefix("is_") if node.kind == "tag_test" else node.at.text
        index = list(fields).index(tag)
        term = self.expression(child)
        has_text = "text" in fields.values()
        if constructing:
            payload = f"(if {term.value} then 1 else 0)" if child.ty == "bool" else term.value
            if has_text:
                number, string = ("0", payload) if child.ty == "text" else (payload, '""')
                pair = f"({index}, {number}, {string})"
            else:
                pair = f"({index}, {payload})"
            return Term(self.bind(ty, f"{pair} -- {tag}"), term.safe, term.calls)
        active = self.bind("Prop", f"{term.value}.1 = {index}")
        if node.kind == "tag_test":
            return Term(active, term.safe, term.calls)
        payload = f"{term.value}.2"
        if has_text:
            payload += ".2" if node.ty == "text" else ".1"
        value = f"({payload} = 1)" if node.ty == "bool" else payload
        return Term(value, self.bind("Prop", f"{term.safe} ∧ {active}"), term.calls)

    def expression(self, node):
        kind, op = node.kind, node.at.text
        if kind == "text":
            return Term(self.bind("String", lean_literal(node.bindings[0])))
        if kind == "text_property" and op in ("length", "byte_length"):
            value = self.expression(node.children[0])
            prop = "length" if op == "length" else "utf8ByteSize"
            return Term(self.bind("Nat", f"{value.value}.{prop}"), value.safe, value.calls)
        if kind == "literal":
            if node.ty == "bool":
                return Term("True" if op == "true" else "False")
            return Term(op.removesuffix("u16"))
        if kind == "name":
            return Term(self.names[op])
        if kind in {"variant", "tag_test", "payload"}:
            return self.variant(node)
        if kind == "call":
            return self.call(node)
        if kind not in {"cast", "unary", "binary", "if"} or (
                kind == "binary" and op in {"*", "/", "%"}):
            raise Limit(f"INCONCLUSIVE: prove does not support {kind} '{node.at.spelling}'", node.at)
        args = [self.expression(c) for c in node.children]
        a = args[0]
        ty = "Prop" if node.ty == "bool" else lean_type(self.functions, node.ty, node.at)
        if kind == "cast":
            return Term(a.value, self.bind("Prop", f"{a.safe} ∧ {a.value} ≤ {MAX_INTEGER[node.ty]}"), a.calls)
        if kind == "unary":
            return Term(self.bind("Prop", f"¬ {a.value}"), a.safe, a.calls)
        b = args[1]
        calls = call_sum([a.calls, b.calls])
        if kind == "if":
            c = args[2]
            selected = (b.calls if b.calls == c.calls else
                        f"(if {a.value} then {b.calls} else {c.calls})")
            calls = call_sum([a.calls, selected])
            value = f"if {a.value} then {b.value} else {c.value}"
            guard = f"{a.safe} ∧ ({a.value} → {b.safe}) ∧ (¬ {a.value} → {c.safe})"
        elif op in ("&&", "||"):
            condition = a.value if op == "&&" else f"¬ {a.value}"
            if b.calls != "0":
                calls = call_sum([a.calls, f"(if {condition} then {b.calls} else 0)"])
            connective = "∧" if op == "&&" else "∨"
            value = f"{a.value} {connective} {b.value}"
            guard = f"{a.safe} ∧ ({condition} → {b.safe})"
        else:
            guard = f"{a.safe} ∧ {b.safe}"
            if op in ("==", "!="):
                relation = "↔" if node.children[0].ty == "bool" else "="
                value = f"({a.value} {relation} {b.value})"
                if op == "!=":
                    value = "¬ " + value
            else:
                operator = {"<=": "≤", ">=": "≥", "<": "<", ">": ">", "+": "+", "-": "-"}[op]
                value = f"{a.value} {operator} {b.value}"
            if op == "+":
                guard += f" ∧ {value} ≤ {MAX_INTEGER[node.ty]}"
            elif op == "-":
                guard += f" ∧ {b.value} ≤ {a.value}"
        return Term(self.bind(ty, value), self.bind("Prop", guard), calls)

    def parameters(self, fn):
        lean_type(self.functions, fn.returns, fn.name)
        binders = []
        for i, (token, ty) in enumerate(fn.params):
            arg = f"x{i}"
            binders.append(f"({arg} : {lean_type(self.functions, ty, token)})")
            self.names[token.text] = self.bind("Prop", f"{arg} = true") if ty == "bool" else arg
        return binders

    def function(self, fn):
        admitted = "True"
        obligations = []
        for clause in fn.requires:
            term = self.expression(clause)
            obligations.append(f"({admitted} → {term.safe})")
            admitted = self.bind("Prop", f"{admitted} ∧ {term.value}")
        eager = []
        calls = ["1"]  # The runtime charges once on entry, even for a parameterless function.
        for token, expr in fn.locals:
            term = self.expression(expr)
            eager.append(term.safe)
            calls.append(term.calls)
            self.names[token.text] = term.value
        body = self.expression(fn.body)
        self.names["result"] = body.value
        eager.append(body.safe)
        calls.append(body.calls)
        for clause in fn.ensures:
            term = self.expression(clause)
            eager.extend((term.safe, term.value))
        pre_safe = " ∧ ".join(obligations) or "True"
        return Term(body.value, " ∧ ".join(eager), call_sum(calls)), admitted, pre_safe


def lean_source(functions, fn, witness):
    if any(ty not in PROOF_INPUTS for _, ty in fn.params):
        raise Limit("INCONCLUSIVE: prove entry parameters must be u8, u16, bool or text", fn.name)
    helpers = {}
    translation = Translation(functions, helpers)
    binders = translation.parameters(fn)
    result, admitted, pre_safe = translation.function(fn)
    bounds = [f"(_h{i} : x{i} ≤ {MAX_INTEGER[ty]})"
              for i, (_, ty) in enumerate(fn.params) if ty in MAX_INTEGER]
    text_args = [f"x{i}" for i, (_, ty) in enumerate(fn.params) if ty == "text"]
    bounds.extend(f"(_bytes_{arg} : {arg}.utf8ByteSize ≤ {MAX_TEXT_BYTES})" for arg in text_args)
    arguments = [f"x{i}" for i in range(len(fn.params))]
    goal = (f"({pre_safe}) ∧ (need = true → {admitted}) ∧ "
            f"({admitted} → ({result.safe}) ∧ {result.calls} ≤ {CALL_BUDGET})")
    definitions = []
    if text_args:
        definitions.extend([
            "private theorem scalarCount_le_bytes (s : String) : s.length ≤ s.utf8ByteSize := by",
            "  cases s with", "  | mk cs =>", "    change cs.length ≤ String.utf8ByteSize.go cs",
            "    induction cs with", "    | nil => decide", "    | cons c cs ih =>",
            "      simp only [List.length_cons, String.utf8ByteSize.go]",
            "      have h := Char.utf8Size_pos c", "      omega", "",
        ])
    if helpers:
        definitions.extend(["structure CallResult (α : Type) where",
                            "  value : α", "  valid : Prop", "  calls : Nat", ""])
    for _, lines in helpers.values():
        definitions.extend([*lines, ""])
    unfold = ", ".join(["contract", *(name for name, _ in helpers.values())])
    solve = f"simp [{unfold}] <;> (repeat' split at *) <;> (try simp_all) <;> omega"
    concrete = f"simp [{unfold}] <;> decide"
    # Generalizing text avoids forcing the kernel to reduce long UTF-8 literals.
    texts = dict.fromkeys(value for value in witness if isinstance(value, str) and value)
    admission = [f"  {concrete}"]
    if texts:
        admission = ["  first", "  |"]
        for i, value in enumerate(texts):
            admission.append(f"    generalize {lean_literal(value)} = w{i}")
            admission.append(f"    have _length_w{i} := scalarCount_le_bytes w{i}")
        admission.extend([f"    {solve}", f"  | {concrete}"])
    parameters = ", ".join(f"x{i} = {token.text}: {ty}" for i, (token, ty) in enumerate(fn.params))
    return "\n".join([
        f"-- Sated entry {fn.name.spelling} ({parameters})",
        "-- need=true also requires the given input to satisfy every entry precondition.",
        "import Lean.Elab.Tactic.Omega",
        "namespace SatedProof",
        "set_option linter.unusedVariables false",
        *definitions,
        "def contract (need : Bool) " + " ".join(binders) + " : Prop :=",
        *translation.lines, "  " + goal, "",
        "theorem admitted : contract true " + " ".join(map(lean_literal, witness)) + " := by",
        *admission, "",
        "theorem all_inputs " + " ".join(binders + bounds) + " :",
        "    contract false " + " ".join(arguments) + " := by",
        *(f"  have _length_{arg} := scalarCount_le_bytes {arg}" for arg in text_args),
        f"  {solve}",
        "#print axioms admitted", "#print axioms all_inputs", "end SatedProof", "",
    ])


def check_with_lean(source, fn):
    lean = shutil.which("lean")
    if not lean:
        raise SatedError(f"prove needs Lean {LEAN_VERSION} on PATH", fn.name)
    env = {**os.environ, "ELAN_TOOLCHAIN": f"leanprover/lean4:v{LEAN_VERSION}"}
    env.pop("LEAN_PATH", None)
    env.pop("LEAN_SYSROOT", None)
    with tempfile.TemporaryDirectory(prefix="sated-proof-") as tmp:
        def run(*options):
            try:
                return subprocess.run([lean, *options], cwd=tmp, env=env, capture_output=True,
                                      text=True, timeout=30)
            except subprocess.TimeoutExpired:
                raise Limit("INCONCLUSIVE: Lean exceeded its 30-second time limit", fn.name) from None

        version = run("--githash")
        if version.returncode or version.stdout.strip() != LEAN_COMMIT:
            raise SatedError(f"prove needs the pinned Lean {LEAN_VERSION} ({LEAN_COMMIT[:12]})", fn.name)
        Path(tmp, "Contract.lean").write_text(source, encoding="utf-8")
        checked = run("-t", "0", "-DwarningAsError=true", "Contract.lean")
    if checked.returncode != 0:
        raise Limit("INCONCLUSIVE: Lean could not establish all contract, safety and call-budget obligations; "
                    "use run to replay a suspect input", fn.name)
    # Require both audited theorems, reject incomplete proofs and unexpected axioms.
    lines = checked.stdout.strip().splitlines()
    if len(lines) == 2:
        for name, line in zip(("admitted", "all_inputs"), lines):
            match = re.fullmatch(rf"'SatedProof\.{name}' (?:does not depend on any axioms|"
                                 r"depends on axioms: \[([^\]]+)\])", line)
            if not match:
                break
            axioms = set(match[1].split(", ")) if match[1] else set()
            if not axioms <= {"propext", "Classical.choice", "Quot.sound"}:
                break
        else:
            return
    raise Limit("INCONCLUSIVE: unexpected Lean theorem or axiom audit", fn.name)


def prove(functions, fn, witness, emit_lean):
    source = lean_source(functions, fn, witness)
    try:
        Machine(functions).invoke(fn, witness, verify_entry=True)
    except Excluded:
        raise Limit("INCONCLUSIVE: admission witness is excluded; pass an admitted input with --witness",
                    fn.name) from None
    except Fault as error:
        detail = ""
        if isinstance(error, PostconditionFault) and isinstance(error.result, dict):
            detail = f" (result={display(error.result)})"
        args = ", ".join(map(display, witness))
        raise Fault(f"COUNTEREXAMPLE {fn.name.spelling}({args}): {error}{detail}", error.at) from None
    check_with_lean(source, fn)
    if emit_lean:
        return source.rstrip()
    if any(ty == "text" for _, ty in fn.params):
        domain = f"all typed inputs (text up to {MAX_TEXT_BYTES:,} UTF-8 bytes each)"
    else:
        total = input_count(fn)
        noun = "input" if total == 1 else "inputs"
        domain = f"{total:,} typed {noun}"
    kind = "scalar" if fn.returns in DOMAINS else "variant result"
    if fn.returns == "text":
        kind = "text"
    return (f"PROVED {fn.name.spelling}: checked {kind} contract over {domain} "
            f"(Lean {LEAN_VERSION}); admitted witness ({', '.join(map(display, witness))})")
