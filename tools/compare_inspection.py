"""Compare a tolerance-band CLI and its boundary diagnostics across three languages."""
from itertools import product
import json
from pathlib import Path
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
    subprocess.run([sys.executable, "-m", "sated", "build", sources["Sated"], "inspect",
                    "-o", out / "sated"], cwd=ROOT, check=True, stdout=sys.stderr)
    subprocess.run(["rustc", "--edition=2021", sources["Rust"], "-o", out / "rust"], check=True)
    subprocess.run(["tsc", "--strict", "--target", "es2022", "--outDir", out,
                    sources["TypeScript"]], check=True)
    return {"Sated": [out / "sated"], "Rust": [out / "rust"],
            "TypeScript": ["node", out / "inspection.js"]}


def check_inputs(programs):
    fixtures = list(product((0, 1, 100, 65534, 65535), repeat=3))
    for name, command in programs.items():
        for reading, low, high in fixtures:
            expected = {"err": "reversed_bounds"} if high < low else {"ok": low <= reading <= high}
            raw = subprocess.check_output([*command, *map(str, (reading, low, high))])
            if json.loads(raw) != expected:
                raise ValueError((name, reading, low, high, raw))
        for args in [[], ["65536", "0", "100"], ["-1", "0", "100"], ["x", "0", "100"]]:
            if subprocess.run([*command, *args], capture_output=True).returncode == 0:
                raise ValueError((name, args))
        print(f"{name}: {len(fixtures)} outputs and 4 input rejections matched")


def check_boundary_diagnostics(out):
    inputs = {}
    for name, path in SOURCES.items():
        original = path.read_text(encoding="utf-8")
        old, new = BOUNDARY_EDITS[name]
        if original.count(old) != 1:
            raise ValueError(f"{name}: expected one body expression to change")
        inputs[name] = out / path.name
        inputs[name].write_text(original.replace(old, new), encoding="utf-8")
    for name, command in build_programs(inputs, out).items():
        run = subprocess.run([*command, "100", "90", "100"], capture_output=True, text=True)
        if name == "Sated":
            if run.returncode != 1 or "postcondition failed" not in run.stderr:
                raise ValueError((name, run.returncode, run.stderr, run.stdout))
            print(f"{name}: changed upper bound triggered the declared postcondition on (100, 90, 100)")
        else:
            if run.returncode != 0 or json.loads(run.stdout) != {"ok": False}:
                raise ValueError((name, run.returncode, run.stderr, run.stdout))
            print(f"{name}: changed upper bound returned false; inclusive test oracle expected true")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory)
        check_inputs(build_programs(SOURCES, out))
        changed = out / "changed"
        changed.mkdir()
        check_boundary_diagnostics(changed)
