"""Check arithmetic boundaries and positive controls in compiled, local programs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "add": ((254, 1, 0), (255, 1, 0), "255", "0", "u8 overflow"),
    "sub": ((1, 1, 0), (0, 1, 0), "0", "255", "u8 underflow"),
    "narrow": ((0, 0, 255), (0, 0, 256), "255", "0", "u8 overflow"),
}


def run():
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        src = out / "arithmetic.sated"
        src.write_text("fn add(a:u8,b:u8,w:u16)->u8 {a+b}\n"
                       "fn sub(a:u8,b:u8,w:u16)->u8 {a-b}\n"
                       "fn narrow(a:u8,b:u8,w:u16)->u8 {w.u8}\n")
        for profile in ("Sated native", "Rust debug", "Rust release", "Rust release checked APIs"):
            report = results[profile] = {}
            binary = out / "program"
            if profile.startswith("Rust"):
                flags = [] if profile == "Rust debug" else ["-O"]
                subprocess.run(["rustc", "--edition=2021", *flags, ROOT / "tests/safety_arithmetic.rs",
                                "-o", binary], check=True)
            for op, (good, bad, correct, wrapped, fault) in CASES.items():
                if profile == "Sated native":
                    subprocess.run([sys.executable, "-m", "sated", "build", src, op, "-o", binary],
                                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
                    cmd = [binary]
                else:
                    cmd = [binary, ("checked_" if profile.endswith("APIs") else "") + op]
                control = subprocess.check_output([*cmd, *map(str, good)], text=True).strip()
                edge = subprocess.run([*cmd, *map(str, bad)], capture_output=True, text=True)
                if control != correct:
                    raise ValueError((profile, op, control))
                wraps = profile == "Rust release" or (profile == "Rust debug" and op == "narrow")
                if wraps:
                    if edge.returncode or edge.stdout.strip() != wrapped:
                        raise ValueError((profile, op, edge))
                else:
                    error = fault if profile == "Sated native" else "panicked"
                    if edge.returncode == 0 or error not in edge.stderr:
                        raise ValueError((profile, op, edge))
                report[op] = {"positive": int(control), "boundary": int(wrapped) if wraps else "rejected"}
    return results


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
