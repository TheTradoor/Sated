"""Compare a tolerance-band CLI and its boundary diagnostics across three languages."""
import argparse
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "Sated": ROOT / "examples/industry/inspection.sated",
    "Rust": ROOT / "tests/inspection.rs",
    "TypeScript": ROOT / "tests/inspection.ts",
}
# Mutate only the implementation. The inclusive specification stays fixed.
BOUNDARY_EDITS = {
    "Sated": ("Inspection.ok(reading >= low && reading <= high)",
              "Inspection.ok(reading >= low && reading < high)"),
    "Rust": ("(low..=high).contains", "(low..high).contains"),
    "TypeScript": ("return { ok: low <= reading && reading <= high }",
                   "return { ok: low <= reading && reading < high }"),
}


def build_programs(sources, out):
    programs = {}
    for name, path in sources.items():
        command, executable = commands(name, path, out)
        subprocess.run(command, cwd=ROOT, check=True, stdout=sys.stderr)
        programs[name] = executable
    return programs


def commands(name, path, out):
    if name == "Sated":
        return ([sys.executable, "-m", "sated", "build", path, "inspect", "-o", out / "sated"], [out / "sated"])
    if name == "Rust":
        return (["rustc", "--edition=2021", path, "-o", out / "rust"], [out / "rust"])
    return (["tsc", "--strict", "--target", "es2022", "--outDir", out, path],
            ["node", out / "inspection.js"])


def check_inputs(programs):
    fixtures = list(product((0, 1, 100, 65534, 65535), repeat=3))
    report = {}
    for name, command in programs.items():
        for reading, low, high in fixtures:
            expected = {"err": "reversed_bounds"} if high < low else {"ok": low <= reading <= high}
            raw = subprocess.check_output([*command, *map(str, (reading, low, high))])
            if json.loads(raw) != expected:
                raise ValueError((name, reading, low, high, raw))
        for args in [[], ["65536", "0", "100"], ["-1", "0", "100"], ["x", "0", "100"]]:
            if subprocess.run([*command, *args], capture_output=True).returncode == 0:
                raise ValueError((name, args))
        report[name] = {"outputs_matched": len(fixtures), "invalid_inputs_rejected": 4}
    return report


def check_boundary_diagnostics(out):
    inputs = {}
    for name, path in SOURCES.items():
        original = path.read_text(encoding="utf-8")
        old, new = BOUNDARY_EDITS[name]
        if original.count(old) != 1:
            raise ValueError(f"{name}: expected one body expression to change")
        inputs[name] = out / path.name
        inputs[name].write_text(original.replace(old, new), encoding="utf-8")
    report = {}
    for name, command in build_programs(inputs, out).items():
        run = subprocess.run([*command, "100", "90", "100"], capture_output=True, text=True)
        if name == "Sated":
            if run.returncode != 1 or "postcondition failed" not in run.stderr:
                raise ValueError((name, run.returncode, run.stderr, run.stdout))
            report[name] = {"default_reaction": "postcondition failure", "oracle_detected_change": True}
        else:
            if run.returncode != 0 or json.loads(run.stdout) != {"ok": False}:
                raise ValueError((name, run.returncode, run.stderr, run.stdout))
            report[name] = {"default_reaction": "returned false", "oracle_detected_change": True}
    return report


def check_typo_repair(out):
    sites = {"Sated": "Inspection.ok(reading", "Rust": "contains(&reading", "TypeScript": "ok: low <= reading"}
    report = {}
    for name, source in SOURCES.items():
        original = source.read_text()
        site = sites[name]
        typo = site.replace("reading", "readign")
        if original.count(site) != 1:
            raise ValueError((name, site))
        changed = original.replace(site, typo)
        line = next(i for i, text in enumerate(changed.splitlines(), 1) if "readign" in text)
        column = changed.splitlines()[line - 1].index("readign") + 1
        path = out / source.name
        path.write_text(changed)
        build, run = commands(name, path, out)
        broken = subprocess.run(build, cwd=ROOT, capture_output=True, text=True)
        diagnostic = broken.stderr + broken.stdout
        # rustc and Sated print file:line:column; tsc prints file(line,column).
        located = bool(re.search(rf"{re.escape(path.name)}(?::{line}:{column}\b|\({line},{column}\))", diagnostic))
        if not broken.returncode or "readign" not in diagnostic or not located:
            raise ValueError((name, diagnostic))
        suggested = bool(re.search(r"(?:mean|similar name exists)[^\n]*['`]reading['`]", diagnostic, re.I | re.S))
        if name == "Rust":
            machine = subprocess.run([*build, "--error-format=json"], capture_output=True, text=True)
            children = [child for line_json in machine.stderr.splitlines()
                        for child in json.loads(line_json).get("children", [])]
            suggested = any(span.get("suggested_replacement") == "reading"
                            for child in children for span in child.get("spans", []))
        path.write_text(changed.replace(typo, site))
        subprocess.run(build, cwd=ROOT, check=True, capture_output=True)
        result = subprocess.check_output([*run, "100", "90", "100"])
        if json.loads(result) != {"ok": True}:
            raise ValueError((name, result))
        report[name] = {"file_line_column": [path.name, line, column], "suggested_reading": suggested,
                        "repair_files": 1, "repair_lines": 1, "commands_to_rebuild_and_run": 2,
                        "repaired_boundary_passed": True}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="also save the machine-readable results")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory)
        report = {"input_parity": check_inputs(build_programs(SOURCES, out))}
        for name, fn in (("boundary_edit", check_boundary_diagnostics), ("typo_repair", check_typo_repair)):
            dest = out / name
            dest.mkdir()
            report[name] = fn(dest)
    data = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(data)
    sys.stdout.write(data)
