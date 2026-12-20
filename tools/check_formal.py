"""Check the Lean proofs and compare every declared case with both Sated backends."""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_file import check_files
from tools.check_wide import check_wide
from tools.check_text import check_text
from sated.checker import load
from sated.native import emit
from sated.portable_ir import execute, lower_entry
from sated.proof import LEAN_COMMIT
from sated.runtime import CALL_BUDGET, DOMAINS, Excluded, Fault, Limit, Machine, display

FORMAL = ROOT / "formal"
ALLOWED_AXIOMS = {"propext", "Quot.sound"}
OPS = ("add", "sub", "mul", "quot", "rem")
BYTE_CASES = ("staged", "pre_fault", "body_fault", "post_overflow", "child", "parent")
FOLDS = ("workdays", "alternating", "early_fault", "nested_cost")
FIXTURES = (*OPS, "withdraw", *BYTE_CASES, "flagged", *FOLDS)
MESSAGES = {"u8 overflow": "overflow", "u8 underflow": "underflow",
            "division by zero": "division-by-zero", "remainder by zero": "remainder-by-zero"}
PIN = (ROOT / "lean-toolchain").read_text().strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command, *, cwd, env=None, output=None, expected=0):
    proc = subprocess.run(command, cwd=cwd, env=env, stdout=output or subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)
    if proc.returncode != expected:
        detail = proc.stderr[-3000:]
        if proc.stdout:
            detail += proc.stdout[-3000:]
        elif output is not None:
            output.flush()
            with open(output.name, "rb") as log:
                detail += log.read(1500).decode("utf-8", errors="replace")
        raise RuntimeError(f"{Path(command[0]).name} returned {proc.returncode}, expected {expected}: {detail}")
    return proc


def parse_audit(log, spec_source, namespace="Sated"):
    declared = re.findall(r"^theorem (\w+)", spec_source, re.MULTILINE)
    if not declared:
        raise RuntimeError("no specification theorems found")
    found = {}
    for line in log.strip().splitlines():
        match = re.fullmatch(rf"'{re.escape(namespace)}\.(\w+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]+)\])", line)
        if not match:
            raise RuntimeError(f"unexpected axiom audit line: {line}")
        name, values = match.groups()
        axioms = values.split(", ") if values else []
        if name in found or not set(axioms) <= ALLOWED_AXIOMS:
            raise RuntimeError(f"unexpected axiom or duplicate theorem: {line}")
        found[name] = axioms
    if sorted(declared) != sorted(found):
        raise RuntimeError("axiom audit does not cover the declared theorems exactly")
    return found


def lean_toolchain(work):
    lean = shutil.which("lean")
    if not lean:
        raise RuntimeError(f"install {PIN} and put lean on PATH to run the release gate")
    env = {**os.environ, "LEAN_PATH": str(work), "ELAN_TOOLCHAIN": PIN}
    env.pop("LEAN_SYSROOT", None)
    version = run([lean, "--short-version"], cwd=FORMAL, env=env).stdout.strip()
    commit = run([lean, "--githash"], cwd=FORMAL, env=env).stdout.strip()
    if PIN != f"leanprover/lean4:v{version}" or commit != LEAN_COMMIT:
        raise RuntimeError(f"Lean toolchain mismatch: expected {PIN} ({LEAN_COMMIT}), got {version} ({commit})")
    flags = [lean, "-t", "0", "-DwarningAsError=true"]
    return flags, env, version, commit


def check_fixed_scale(work, observations):
    flags, env, version, commit = lean_toolchain(work)
    model = FORMAL / "FixedScale.lean"
    run([*flags, "-o", str(work / "FixedScale.olean"), model.name], cwd=FORMAL, env=env)
    source = model.read_text()
    namespace = "Sated.FixedScale"
    names = re.findall(r"^theorem (\w+)", source, re.MULTILINE)
    audit_file = work / "AuditFixedScale.lean"
    audit_file.write_text("import FixedScale\n" + "".join(f"#print axioms {namespace}.{n}\n" for n in names))
    audit = run([*flags, audit_file.name], cwd=work, env=env)
    theorems = parse_audit(audit.stdout, source, namespace)
    replay = run([*flags, "--run", "FixedScaleReplay.lean", str(observations.resolve())], cwd=FORMAL, env=env)
    return {"version": version, "commit": commit, "trust_level": 0, "theorems": theorems,
            "model_sha256": digest(model), "vm_csv_sha256": digest(observations),
            "comparison": json.loads(replay.stdout)}


def check_lean(work):
    flags, env, version, commit = lean_toolchain(work)
    run([*flags, "-o", str(work / "SatedSpec.olean"), "SatedSpec.lean"], cwd=FORMAL, env=env)
    audit = run([*flags, "Audit.lean"], cwd=FORMAL, env=env)
    proofs = parse_audit(audit.stdout, (FORMAL / "SatedSpec.lean").read_text())
    # Detect a non-checking setup. Genuine checked addition cannot return a wrapped zero.
    invalid = work / "MustFail.lean"
    invalid.write_text("import SatedSpec\nexample : Sated.add8 255 1 = .ok 0 := by rfl\n")
    denial = run([*flags, invalid.name], cwd=work, env=env, expected=1)
    if "rfl" not in denial.stdout + denial.stderr or "error:" not in denial.stdout + denial.stderr:
        raise RuntimeError("negative proof control failed for an unexpected reason")
    oracle = work / "lean.tsv"
    with oracle.open("w") as log:
        run([*flags, "--run", "Oracle.lean"], cwd=FORMAL, env=env, output=log)
    return oracle, {"version": version, "commit": commit, "trust_level": 0,
                    "warnings_as_errors": True, "theorems": proofs,
                    "negative_control": "Lean rejected the claim that 255 + 1 returns zero."}


def expected_types(name):
    if name in (*OPS, "withdraw"):
        return ("u8", "u8")
    return ("bool",) if name == "flagged" else ("u8",)


def build_native(work, functions):
    # Compile the production emitter's functions once. The batch main amortizes process startup.
    compiler = shutil.which("cc")
    if not compiler:
        raise RuntimeError("native conformance requires cc")
    c = emit(functions, functions["withdraw"])
    (work / "program.c").write_text(c)
    lines = ['#define main sated_single_entry_main', '#include "program.c"', '#undef main',
             'int main(void) {']
    for name in FIXTURES:
        types = expected_types(name)
        fn = functions[name]
        if tuple(ty for _, ty in fn.params) != types or fn.returns != ("bool" if name in ("flagged", "alternating") else "u8"):
            raise RuntimeError(f"unexpected conformance fixture signature: {name}")
        variables = ("a", "b")[:len(types)]
        for v, ty in zip(variables, types):
            lines.append(f"for (int {v} = 0; {v} < {len(DOMAINS[ty])}; ++{v}) {{")
        lines.append(f"SatedContext ctx = {{.remaining = {CALL_BUDGET}}};")
        lines.append(f"int value = sated_fn_{name}(&ctx, {', '.join(variables)});")
        fmt = "\\t%d" * len(variables)
        lines.append(f'printf("{name}{fmt}\\t", {", ".join(variables)});')
        lines.extend(['if (ctx.status == 0) printf("R\\t%d\\n", value);',
                      'else printf("F\\t%d\\t%s\\t%d\\t%d\\t%d\\t%d\\n", ctx.status, ctx.message,',
                      '            ctx.result, ctx.boolean, ctx.line, ctx.column);'])
        lines.extend("}" for _ in variables)
    lines.extend(["return ferror(stdout) != 0;", "}"])
    driver = work / "driver.c"
    driver.write_text("\n".join(lines))
    exe = work / "batch"
    run([compiler, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic", driver, "-o", exe], cwd=work)
    path = work / "native.tsv"
    with path.open("w") as log:
        run([exe], cwd=work, output=log)
    return path


@dataclass(frozen=True)
class Observation:
    value: str
    location: tuple | None = None


def fault_code(message):
    if message in MESSAGES:
        return MESSAGES[message]
    pre = re.fullmatch(r"precondition failed in (\w+)", message)
    if pre:
        return "pre/" + pre[1]
    post = re.fullmatch(r"postcondition failed in (\w+) \(result=(true|false|[0-9]+)\)", message)
    if post:
        return f"post/{post[1]}/{post[2]}"
    raise RuntimeError(f"unknown Sated fault: {message}")


def observe(call, *args, **kwargs):
    try:
        value = call(*args, **kwargs)
    except Excluded:
        return Observation("excluded")
    except Limit as exc:
        if str(exc) != "execution budget exhausted at fold":
            raise
        return Observation("fold-limit", (exc.at.line, exc.at.column))
    except Fault as exc:
        return Observation(fault_code(str(exc)), (exc.at.line, exc.at.column))
    return Observation("ok/" + display(value))


def decode_value(v, ty):
    if ty == "bool" and v in ("0", "1"):
        return "true" if v == "1" else "false"
    if ty == "u8" and v.isascii() and v.isdecimal() and 0 <= int(v) <= 255:
        return str(int(v))
    raise RuntimeError(f"invalid native {ty} value: {v}")


def decode_native(fields, ty):
    if len(fields) == 2 and fields[0] == "R":
        return Observation("ok/" + decode_value(fields[1], ty))
    if len(fields) != 7 or fields[0] != "F":
        raise RuntimeError(f"unexpected native row: {fields}")
    _, status, message, actual, boolean, line, column = fields
    if status == "3" and message == "execution budget exhausted at fold":
        return Observation("fold-limit", (int(line), int(column)))
    if status == "4" and boolean in ("0", "1"):
        val = decode_value(actual, "bool" if boolean == "1" else "u8")
        message += f" (result={val})"
    elif status != "1":
        raise RuntimeError(f"unexpected native fault status: {fields}")
    return Observation(fault_code(message), (int(line), int(column)))


def read_row(stream, prefix, length=None):
    fields = stream.readline().rstrip("\n").split("\t")
    if fields[:len(prefix)] != prefix:
        raise RuntimeError(f"missing or out-of-order row for {prefix}: {fields}")
    values = fields[len(prefix):]
    if length is not None and len(values) != length:
        raise RuntimeError(f"incorrect row width for {prefix}: {values}")
    return values


def compare_all(lean, native, functions):
    counts = {}
    verify_count = 0
    ir_count = 0
    with lean.open() as spec, native.open() as compiled:
        for name in FIXTURES:
            count = 0
            outcomes = Counter()
            fn = functions[name]
            ir = None if name in FOLDS else lower_entry(functions, fn)
            modes = 1 if name in OPS else 2
            for args in product(*(DOMAINS[ty] for ty in expected_types(name))):
                identity = [name, *map(display, args)]
                model = read_row(spec, identity, modes)
                fields = read_row(compiled, [name, *(str(int(x)) for x in args)])
                c = decode_native(fields, fn.returns)
                py = observe(Machine(functions).invoke, fn, args)
                if model[0] != py.value or c != py:
                    raise RuntimeError(f"mismatch at {identity}: Lean={model[0]} interpreter={py} native={c}")
                if ir is not None:
                    observed = observe(execute, ir, args)
                    if observed != py:
                        raise RuntimeError(f"IR mismatch at {identity}: interpreter={py} IR={observed}")
                    ir_count += 1
                if modes == 2:
                    entry = observe(Machine(functions).invoke, fn, args, verify_entry=True)
                    if model[1] != entry.value:
                        raise RuntimeError(f"entry mismatch at {identity}: Lean={model[1]} interpreter={entry}")
                    verify_count += 1
                count += 1
                outcomes[py.value.split("/")[0]] += 1
            counts[name] = {"rows": count, "call_outcomes": dict(sorted(outcomes.items()))}
        if spec.readline() or compiled.readline():
            raise RuntimeError("unexpected rows after declared domains")
    return {"three_way_calls": sum(item["rows"] for item in counts.values()),
            "portable_ir_calls": ir_count, "lean_interpreter_verify_entry": verify_count, "by_function": counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print machine-readable evidence")
    parser.add_argument("--fixed-scale-vm", type=Path, help="audit fixed-scale proofs and compare a LiteSVM CSV")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sated-formal-") as tmp:
        work = Path(tmp)
        if args.fixed_scale_vm is not None:
            print(json.dumps(check_fixed_scale(work, args.fixed_scale_vm), indent=2))
            return
        oracle, proof = check_lean(work)
        sources = [FORMAL / "Cases.sated", ROOT / "examples/vault.sated", ROOT / "examples/schedule.sated"]
        functions = load("\n".join(p.read_text() for p in sources))
        native = build_native(work, functions)
        comparison = compare_all(oracle, native, functions)
        wide = check_wide(ROOT, work, PIN)
        text_results = check_text(ROOT, work, PIN, "examples/attendance_row.sated")
        modules = check_text(ROOT, work, PIN, "examples/report.sated")
        files = check_files(ROOT, work, PIN)
        evidence = {"files": files, "modules": modules, "proof": proof, "text": text_results, "wide": wide, "comparison": comparison,
                    "digests": {"lean_rows_sha256": digest(oracle), "native_rows_sha256": digest(native),
                                "spec_sha256": digest(FORMAL / "SatedSpec.lean"),
                                "oracle_sha256": digest(FORMAL / "Oracle.lean"),
                                "file_oracle_sha256": digest(FORMAL / "FileOracle.lean"),
                                "text_oracle_sha256": digest(FORMAL / "TextOracle.lean"),
                                "row_example_sha256": digest(ROOT / "examples/attendance_row.sated"),
                                "wide_oracle_sha256": digest(FORMAL / "WideOracle.lean"),
                                "wide_fixtures_sha256": digest(FORMAL / "WideCases.sated"),
                                "attendance_sha256": digest(ROOT / "examples/attendance.sated"),
                                "fixtures_sha256": digest(FORMAL / "Cases.sated"),
                                "schedule_sha256": digest(ROOT / "examples/schedule.sated")}}
    if args.json:
        print(json.dumps(evidence))
    else:
        print(f"Lean checked {len(proof['theorems'])} theorems. "
              f"{comparison['three_way_calls']:,} three-way calls and "
              f"{comparison['lean_interpreter_verify_entry']:,} verify-entry comparisons matched. "
              f"{wide['three_way_calls']:,} wide arithmetic and list comparisons matched. "
              f"{text_results['three_way_calls']:,} single-file and {modules['three_way_calls']:,} modular text comparisons matched. "
              f"{files['three_way_calls']} end-to-end file comparisons matched.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
