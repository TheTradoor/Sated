"""Compare the independent Lean report to both public streaming entry points."""
import json
import os
import random
import subprocess
import sys


def file_cases():
    fixed = [
        b"", b"\n", b"\r\n", b",0", b"A,0\n", "José,260\nAyu,180\nBima,200\n".encode(),
        b"A,1\r\nB,2", b"A,1\nB,2\r", b"A,1\n\n", b"A,65535\r\nB,0", b"A,65535\nB,1",
        b"A,1\nB,65536\nC,3", b"A,0\nB,01", b"A\0B,2", b"\xf0\x9f", b"A,2\n\xff",
        b"x"*65533+b",0\r\n", b"x"*65534+b",0\n", b"A,1\n\xc0\x80\n",
        b"BAD\n\xff", b"A,65535\nB,1\nBAD", b"A,1,2", b"A,1\r\r\n",
    ]
    rng = random.Random(707)
    names = ["José", "李", "A", "e\u0301", "🦊"]
    for _ in range(40):
        delim = rng.choice(["\n", "\r\n"])
        lines = [f"{rng.choice(names)},{rng.randrange(0, 18000)}"
                 for _ in range(rng.randint(1, 9))]
        if rng.randrange(4) == 0:
            lines[rng.randrange(len(lines))] = rng.choice(["A,01", ",12", "no comma"])
        fixed.append((delim.join(lines) + rng.choice(["", delim])).encode())
    return fixed


def expected_streams(model):
    if "input" in model:
        return 2, b"", f"input: row {model['row']}: {model['input']}\n".encode()
    error = model.get("err")
    if error:
        value = {"err": {k: error[k] for k in ("row", "field", "code")}}
    else:
        value = {k: model[k] for k in ("rows", "total")}
    data = (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    return (1, b"", data) if error else (0, data, b"")


def check_files(root, work, pin):
    cases = file_cases()
    env = {**os.environ, "LEAN_PATH": str(work), "ELAN_TOOLCHAIN": pin}
    env.pop("LEAN_SYSROOT", None)
    payload = "\n".join(json.dumps(list(raw)) for raw in cases) + "\n"
    oracle = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", "--run", "FileOracle.lean"],
                            cwd=root/"formal", env=env, input=payload, text=True, capture_output=True)
    if oracle.returncode:
        raise RuntimeError(oracle.stderr + oracle.stdout)
    models = [json.loads(line) for line in oracle.stdout.splitlines()]
    if len(models) != len(cases):
        raise RuntimeError("incomplete file oracle output")
    src = root/"examples/attendance_file.sated"
    cli = [sys.executable, "-m", "sated"]
    exe = work/"attendance-file"
    subprocess.run(cli + ["build", src, "attendance", "-o", exe], cwd=root, check=True, capture_output=True)
    for i, (raw, model) in enumerate(zip(cases, models)):
        wanted = expected_streams(model)
        for cmd in (cli + ["process", src, "attendance"], [exe]):
            proc = subprocess.run(cmd, input=raw, cwd=root, capture_output=True)
            if (proc.returncode, proc.stdout, proc.stderr) != wanted:
                raise RuntimeError(f"file conformance case {i}, {cmd[0]}: expected {wanted!r}, "
                                   f"got {proc.returncode}, {proc.stdout!r}, {proc.stderr!r}")
    return {"three_way_calls": len(cases), "entries": ["attendance"],
            "compared": ["exit", "stdout bytes", "stderr bytes"]}
