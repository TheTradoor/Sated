"""Translate acyclic Sated functions and their contracts for the pinned Lean kernel."""
from dataclasses import dataclass
from math import prod
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .proof_arithmetic import ARITHMETIC
from .runtime import CALL_BUDGET, Excluded, Fault, Limit, Machine, PostconditionFault, display
from .syntax import MAX_INTEGER, MAX_TEXT_BYTES, SatedError

LEAN_VERSION = "4.19.0"
LEAN_COMMIT = "6caaee842e9495688c1567e78c0e68dbb96942aa"


@dataclass(frozen=True)
class Term:
    value: str
    safe: str = "True"
    calls: str = "0"


PROOF_INPUTS = {*MAX_INTEGER, "bool", "text"}


def entry_fields(functions, fn):
    fields = []
    for i, (token, ty) in enumerate(fn.params):
        if ty in PROOF_INPUTS:
            fields.append((f"x{i}", ty))
            continue
        schema = functions.types.get(ty)
        if not schema or schema.kind != "record":
            raise Limit("INCONCLUSIVE: prove entry parameters must be an unsigned integer, bool, text or a record", token)
        fields.extend((f"x{i}.f{j}", field) for j, field in enumerate(schema.fields.values()))
    return fields


def default_witness(functions, ty):
    defaults = {**dict.fromkeys(MAX_INTEGER, 0), "bool": False, "text": ""}
    if ty in defaults:
        return "" if ty == "text" else display(defaults[ty])
    return display({key: defaults[t] for key, t in functions.types[ty].fields.items()})


def lean_literal(value):
    if isinstance(value, dict):
        return "⟨" + ", ".join(map(lean_literal, value.values())) + "⟩"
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


# Keep these definitions in emitted files so proofs can be replayed without Sated.
SPLIT_TEXT = """private def splitText (s sep : String) : Bool × String × String :=
  let beforeSep := fun c => some c != sep.toList.head?
  let rest := s.toList.dropWhile beforeSep
  (!rest.isEmpty, String.mk (s.toList.takeWhile beforeSep), String.mk rest.tail)
"""

DECIMAL_WORD = """private def decimalWord (s : String) : Option (Fin 65536) := do
  let digits := s.toList
  guard (!digits.isEmpty && digits.length ≤ 5 && !(digits.length > 1 && digits.head? == some '0'))
  guard (digits.all fun c => '0' ≤ c && c ≤ '9')
  let n := digits.foldl (fun acc c => acc * 10 + (c.toNat - '0'.toNat)) 0
  if h : n < 65536 then some ⟨n, h⟩ else none
"""


class ProofModel:
    def __init__(self, functions):
        self.functions = functions
        self.types = {}
        self.definitions = []
        self.text_operations = {}
        self.delimiters = {}
        self.nonlinear = False
        self.helpers = {}

    def lean_type(self, ty, at):
        if ty in MAX_INTEGER:
            return "Nat"
        if ty == "bool":
            return "Bool"
        if ty == "text":
            return "String"
        if ty in self.types:
            return self.types[ty]
        schema = self.functions.types.get(ty)
        if schema is None:
            raise Limit(f"INCONCLUSIVE: unsupported proof type '{ty}'", at)
        fields = [self.lean_type(t, at) for t in schema.fields.values()]
        name = f"Data{len(self.types)}"
        self.types[ty] = name
        variant = schema.kind == "variant"
        self.definitions.extend([f"-- Sated {schema.kind} {ty}", f"structure {name} where"])
        if variant:
            self.definitions.append("  tag : Nat")
        for i, (field, lean) in enumerate(zip(schema.fields, fields)):
            default = " := default" if variant else ""
            self.definitions.append(f"  f{i} : {lean}{default} -- {field}")
        self.definitions.extend(["  deriving DecidableEq, Inhabited", ""])
        return name


def call_sum(parts):
    return " + ".join(count for count in parts if count != "0") or "0"


class Translation:
    def __init__(self, model):
        self.model = model
        self.functions = model.functions
        self.helpers = model.helpers
        self.lines = []
        self.names = {}

    def bind(self, ty, expression):
        name = f"v{len(self.lines)}"
        self.lines.append(f"  let {name} : {ty} := {expression}")
        return name

    def call(self, node):
        op = node.at.text
        fn = self.functions[op]
        ty = self.model.lean_type(fn.returns, fn.name)
        if op not in self.helpers:
            helper = Translation(self.model)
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

    def aggregate(self, node):
        building = node.kind in ("record", "variant")
        owner = node.ty if building else node.children[0].ty
        ty = self.model.lean_type(owner, node.at)
        fields = list(self.functions.types[owner].fields)
        terms = [self.expression(child) for child in node.children]
        if building:
            values = [f"(decide {t.value})" if child.ty == "bool" else t.value
                      for child, t in zip(node.children, terms)]
            if node.kind == "record":
                expr = "⟨" + ", ".join(values) + "⟩"
            else:
                i = fields.index(node.at.text)
                expr = f"{{ tag := {i}, f{i} := {values[0]} }}"
            safe = self.bind("Prop", " ∧ ".join(t.safe for t in terms))
            return Term(self.bind(ty, expr), safe, call_sum(t.calls for t in terms))
        base, = terms
        field = node.at.text.removeprefix("is_") if node.kind == "tag_test" else node.at.text
        i = fields.index(field)
        active = f"{base.value}.tag = {i}"
        if node.kind == "tag_test":
            return Term(self.bind("Prop", active), base.safe, base.calls)
        safe = self.bind("Prop", f"{base.safe} ∧ {active}") if node.kind == "payload" else base.safe
        value = f"{base.value}.f{i}"
        return Term(f"({value} = true)" if node.ty == "bool" else value, safe, base.calls)

    def text_operation(self, node):
        base = self.expression(node.children[0])
        op = node.at.text
        if node.kind == "method":
            sep = self.expression(node.children[1])
            self.model.text_operations["split"] = SPLIT_TEXT
            if node.children[1].kind == "text":
                literal = node.children[1].bindings[0]
                self.model.delimiters[literal] = len(literal)
            parts = self.bind("(Bool × String × String)", f"splitText {base.value} {sep.value}")
            projection = {"contains": ".1 = true", "before": ".2.1", "after": ".2.2"}[op]
            safe = self.bind("Prop", f"{base.safe} ∧ {sep.safe} ∧ {sep.value}.length = 1")
            return Term(f"({parts}{projection})", safe, call_sum([base.calls, sep.calls]))
        if op in ("length", "byte_length"):
            prop = "length" if op == "length" else "utf8ByteSize"
            return Term(self.bind("Nat", f"{base.value}.{prop}"), base.safe, base.calls)
        self.model.text_operations["decimal"] = DECIMAL_WORD
        parsed = self.bind("Option (Fin 65536)", f"decimalWord {base.value}")
        valid = self.bind("Prop", f"{parsed} ≠ none")
        if op == "fits_u16":
            return Term(valid, base.safe, base.calls)
        if op == "to_u16":
            return Term(self.bind("Nat", f"({parsed}.getD 0).val"),
                        self.bind("Prop", f"{base.safe} ∧ {valid}"), base.calls)
        raise Limit(f"INCONCLUSIVE: unsupported text operation '{op}'", node.at)

    def expression(self, node):
        kind, op = node.kind, node.at.text
        if kind == "text":
            return Term(self.bind("String", lean_literal(node.bindings[0])))
        if kind in ("method", "text_property"):
            return self.text_operation(node)
        if kind == "literal":
            if node.ty == "bool":
                return Term("True" if op == "true" else "False")
            return Term(op.partition("u")[0])
        if kind == "name":
            return Term(self.names[op])
        if kind in {"record", "variant", "field", "tag_test", "payload"}:
            return self.aggregate(node)
        if kind == "call":
            return self.call(node)
        if kind not in {"cast", "unary", "binary", "if"}:
            raise Limit(f"INCONCLUSIVE: prove does not support {kind} '{node.at.spelling}'", node.at)
        args = [self.expression(c) for c in node.children]
        a = args[0]
        ty = "Prop" if node.ty == "bool" else self.model.lean_type(node.ty, node.at)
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
                operator = {"<=": "≤", ">=": "≥", "<": "<", ">": ">", "+": "+", "-": "-",
                            "*": "*", "/": "/", "%": "%"}[op]
                value = f"{a.value} {operator} {b.value}"
            if op in ("*", "/", "%"):
                self.model.nonlinear = True
            if op in ("+", "*"):
                guard += f" ∧ {value} ≤ {MAX_INTEGER[node.ty]}"
            elif op in ("/", "%"):
                guard += f" ∧ 0 < {b.value}"
            elif op == "-":
                guard += f" ∧ {b.value} ≤ {a.value}"
        return Term(self.bind(ty, value), self.bind("Prop", guard), calls)

    def parameters(self, fn):
        self.model.lean_type(fn.returns, fn.name)
        binders = []
        for i, (token, ty) in enumerate(fn.params):
            arg = f"x{i}"
            binders.append(f"({arg} : {self.model.lean_type(ty, token)})")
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
    fields = entry_fields(functions, fn)
    model = ProofModel(functions)
    helpers = model.helpers
    translation = Translation(model)
    binders = translation.parameters(fn)
    result, admitted, pre_safe = translation.function(fn)
    bounds = [f"(_h{i} : {arg} ≤ {MAX_INTEGER[ty]})"
              for i, (arg, ty) in enumerate(fields) if ty in MAX_INTEGER]
    text_args = [arg for arg, ty in fields if ty == "text"]
    bounds.extend(f"(_bytes{i} : {arg}.utf8ByteSize ≤ {MAX_TEXT_BYTES})" for i, arg in enumerate(text_args))
    arguments = [f"x{i}" for i in range(len(fn.params))]
    goal = (f"({pre_safe}) ∧ (need = true → {admitted}) ∧ "
            f"({admitted} → ({result.safe}) ∧ {result.calls} ≤ {CALL_BUDGET})")
    definitions = [*model.text_operations.values(), *model.definitions]
    for i, (literal, length) in enumerate(model.delimiters.items()):
        definitions.append(f"@[simp] private theorem delimSize{i} : "
                           f"{lean_literal(literal)}.length = {length} := by decide")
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
    if model.nonlinear:
        definitions.insert(0, ARITHMETIC)
        solve = (f"simp [{unfold}] <;> (repeat' first | apply And.intro | intro) <;> "
                 "(first | assumption | omega | grind (splits := 12) [Nat.div_le_self, "
                 "Nat.div_mul_le_self, = ceilDiv])")
    concrete = f"simp [{unfold}] <;> decide"
    # Generalizing text avoids forcing the kernel to reduce long UTF-8 literals.
    leaves = (item for value in witness for item in (value.values() if isinstance(value, dict) else (value,)))
    texts = dict.fromkeys(value for value in leaves if isinstance(value, str) and value)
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
        *(["import Lean.Elab.Tactic.Grind"] if model.nonlinear else []),
        "namespace SatedProof",
        "set_option linter.unusedVariables false",
        *definitions,
        "def contract (need : Bool) " + " ".join(binders) + " : Prop :=",
        *translation.lines, "  " + goal, "",
        "theorem admitted : contract true " + " ".join(map(lean_literal, witness)) + " := by",
        *admission, "",
        "theorem all_inputs " + " ".join(binders + bounds) + " :",
        "    contract false " + " ".join(arguments) + " := by",
        *(f"  have _length{i} := scalarCount_le_bytes {arg}" for i, arg in enumerate(text_args)),
        f"  {solve}",
        "#print axioms admitted", "#print axioms all_inputs", "end SatedProof", "",
    ])


def check_with_lean(source, fn, timeout_seconds):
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
                                      text=True, timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                raise Limit(f"INCONCLUSIVE: Lean exceeded its {timeout_seconds}-second time limit", fn.name) from None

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
    audited = {}
    if len(lines) == 2:
        for name, line in zip(("admitted", "all_inputs"), lines):
            match = re.fullmatch(rf"'SatedProof\.{name}' (?:does not depend on any axioms|"
                                 r"depends on axioms: \[([^\]]+)\])", line)
            if not match:
                break
            axioms = set(match[1].split(", ")) if match[1] else set()
            if not axioms <= {"propext", "Classical.choice", "Quot.sound"}:
                break
            audited["SatedProof."+name] = sorted(axioms)
        else:
            return audited
    raise Limit("INCONCLUSIVE: unexpected Lean theorem or axiom audit", fn.name)


def prove(functions, fn, witness, emit_lean, receipt=False, timeout_seconds=30):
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
    audited = check_with_lean(source, fn, timeout_seconds)
    if receipt:
        return {"status": "proved", "scope": "source contract", "entry": fn.name.text, "witness": witness,
                "normalized_sources_sha256": functions.source_hashes,
                "authorization_clauses": fn.authorization_count,
                "preconditions": [{"file": c.at.file, "line": c.at.line, "column": c.at.column} for c in fn.requires],
                "lean_version": LEAN_VERSION, "lean_commit": LEAN_COMMIT, "theorem_axioms": audited,
                "timeout_seconds": timeout_seconds,
                "generated_lean_sha256": hashlib.sha256(source.encode()).hexdigest()}
    if emit_lean:
        return source.rstrip()
    fields = entry_fields(functions, fn)
    if any(ty == "text" for _, ty in fields):
        domain = f"all typed inputs (text up to {MAX_TEXT_BYTES:,} UTF-8 bytes each)"
    else:
        total = prod((2 if ty == "bool" else MAX_INTEGER[ty] + 1) for _, ty in fields)
        noun = "input" if total == 1 else "inputs"
        count = f"{total:,}" if total.bit_length() <= 1024 else f"2^{total.bit_length() - 1}"
        domain = f"{count} typed {noun}"
    kind = "scalar" if fn.returns in MAX_INTEGER or fn.returns == "bool" else "text"
    if fn.returns in functions.types:
        kind = functions.types[fn.returns].kind + " result"
    return (f"PROVED {fn.name.spelling}: checked {kind} contract over {domain} "
            f"(Lean {LEAN_VERSION}); admitted witness ({', '.join(map(display, witness))})")
