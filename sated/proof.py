"""Lower straight-line scalar contracts to Lean and check them with the pinned kernel."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .runtime import DOMAINS, Excluded, Fault, Limit, Machine, display, input_count
from .syntax import MAX_INTEGER, SatedError

LEAN_VERSION = "4.19.0"
LEAN_COMMIT = "6caaee842e9495688c1567e78c0e68dbb96942aa"


@dataclass(frozen=True)
class Term:
    value: str
    safe: str = "True"


class Translation:
    def __init__(self):
        self.lines = []
        self.names = {}

    def bind(self, ty, expression):
        name = f"v{len(self.lines)}"
        self.lines.append(f"  let {name} : {ty} := {expression}")
        return name

    def expression(self, node):
        kind, op = node.kind, node.at.text
        if kind == "literal":
            if node.ty == "bool":
                return Term("True" if op == "true" else "False")
            return Term(op.removesuffix("u16"))
        if kind == "name":
            return Term(self.names[op])
        if kind not in {"cast", "unary", "binary", "if"} or (
                kind == "binary" and op in {"*", "/", "%"}):
            raise Limit(f"INCONCLUSIVE: prove does not support {kind} '{node.at.spelling}'", node.at)
        args = [self.expression(c) for c in node.children]
        a = args[0]
        ty = "Prop" if node.ty == "bool" else "Nat"
        if kind == "cast":
            return Term(a.value, self.bind("Prop", f"{a.safe} ∧ {a.value} ≤ {MAX_INTEGER[node.ty]}"))
        if kind == "unary":
            return Term(self.bind("Prop", f"¬ {a.value}"), a.safe)
        b = args[1]
        if kind == "if":
            c = args[2]
            value = f"if {a.value} then {b.value} else {c.value}"
            guard = f"{a.safe} ∧ ({a.value} → {b.safe}) ∧ (¬ {a.value} → {c.safe})"
        elif op in ("&&", "||"):
            condition = a.value if op == "&&" else f"¬ {a.value}"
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
        return Term(self.bind(ty, value), self.bind("Prop", guard))

    def contract(self, fn):
        admitted = "True"
        obligations = []
        for clause in fn.requires:
            term = self.expression(clause)
            obligations.append(f"({admitted} → {term.safe})")
            admitted = self.bind("Prop", f"{admitted} ∧ {term.value}")
        eager = []
        for token, expr in fn.locals:
            term = self.expression(expr)
            eager.append(term.safe)
            self.names[token.text] = term.value
        body = self.expression(fn.body)
        self.names["result"] = body.value
        eager.append(body.safe)
        for clause in fn.ensures:
            term = self.expression(clause)
            eager.extend((term.safe, term.value))
        obligations.extend((f"(need = true → {admitted})",
                            f"({admitted} → ({' ∧ '.join(eager)}))"))
        return " ∧ ".join(obligations)


def lean_source(fn, witness):
    if fn.returns not in DOMAINS or any(ty not in DOMAINS for _, ty in fn.params):
        raise Limit("INCONCLUSIVE: prove supports only u8, u16 and bool functions", fn.name)
    translation = Translation()
    binders, bounds, arguments = [], [], []
    for i, (token, ty) in enumerate(fn.params):
        arg = f"x{i}"
        arguments.append(arg)
        binders.append(f"({arg} : {'Bool' if ty == 'bool' else 'Nat'})")
        if ty == "bool":
            translation.names[token.text] = translation.bind("Prop", f"{arg} = true")
        else:
            translation.names[token.text] = arg
            bounds.append(f"(_h{i} : {arg} ≤ {MAX_INTEGER[ty]})")
    goal = translation.contract(fn)
    parameters = ", ".join(f"x{i} = {token.text}: {ty}" for i, (token, ty) in enumerate(fn.params))
    return "\n".join([
        f"-- Sated entry {fn.name.spelling} ({parameters})",
        "-- need=true also requires the given input to satisfy every entry precondition.",
        "import Lean.Elab.Tactic.Omega",
        "namespace SatedProof",
        "set_option linter.unusedVariables false",
        "def contract (need : Bool) " + " ".join(binders) + " : Prop :=",
        *translation.lines, "  " + goal, "",
        "theorem admitted : contract true " + " ".join(map(display, witness)) + " := by",
        "  unfold contract", "  decide", "",
        "theorem all_inputs " + " ".join(binders + bounds) + " :",
        "    contract false " + " ".join(arguments) + " := by",
        "  simp [contract] <;> (repeat' split at *) <;> (try simp_all) <;> omega",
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
        raise Limit("INCONCLUSIVE: Lean could not prove safety and all postconditions; "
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
    source = lean_source(fn, witness)
    try:
        Machine(functions).invoke(fn, witness, verify_entry=True)
    except Excluded:
        raise Limit("INCONCLUSIVE: admission witness is excluded; pass an admitted input with --witness",
                    fn.name) from None
    except Fault as error:
        raise Fault(f"COUNTEREXAMPLE {fn.name.spelling}({', '.join(map(display, witness))}): {error}",
                    error.at) from None
    check_with_lean(source, fn)
    if emit_lean:
        return source.rstrip()
    total = input_count(fn)
    noun = "input" if total == 1 else "inputs"
    return (f"PROVED {fn.name.spelling}: checked scalar contract over {total:,} typed {noun} "
            f"(Lean {LEAN_VERSION}); admitted witness ({', '.join(map(display, witness))})")
