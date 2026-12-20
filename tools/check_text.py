"""Compare the Lean text model against the Sated interpreter and native executables."""
import json
import os
import random
import subprocess

from sated.__main__ import input_value
from sated.modules import load_project
from sated.native import emit
from sated.runtime import Machine
from sated.syntax import SatedError


def vectors():
    names = ("José", "李", "Jose\u0301", "🦊", "", 'A"B', "a\\b", "\t", " ", "👩‍💻")
    counts = ("0", "260", "65535", "65536", "", "01", "９", "2,3", "-1", " 1")
    for i, name in enumerate(names):
        for count in counts:
            yield (name + "," + count).encode(), i + 1
    for text in ("", ",", "José", "李", "a,b,c", "🦊,65536", "A\nB,256"):
        yield text.encode(), 65535
    for scalar in (1, 0x7f, 0x80, 0x7ff, 0x800, 0xd7ff, 0xe000, 0xffff, 0x10000, 0x10ffff):
        raw = chr(scalar).encode()
        yield raw, 0
        for length in range(1, len(raw)):
            yield raw[:length], 0
    for invalid in ("80", "bf", "c080", "c1bf", "e08080", "eda080", "f0808080",
                    "f4908080", "f5808080", "ff", "c241", "e1a041", "f1808041"):
        yield bytes.fromhex(invalid), 42
    rng = random.Random(501)
    for _ in range(48):
        yield bytes(rng.randrange(1, 256) for _ in range(rng.randrange(1, 12))), 7


def check_text(root, work, pin, source):
    functions = load_project(root / source)
    names = ("read_row", "count_or_zero", "scalar_length", "byte_length")
    for name in names:
        cfile = work / (name + ".c")
        cfile.write_text(emit(functions, functions[name]))
        subprocess.run(["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        str(cfile), "-o", str(work / name)], check=True)
    cases = list(vectors())
    inputs = [json.dumps(dict(id=i, row=row, bytes=list(raw))) for i, (raw, row) in enumerate(cases)]
    env = {**os.environ, "LEAN_PATH": str(work), "ELAN_TOOLCHAIN": pin}
    env.pop("LEAN_SYSROOT", None)
    lean = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", "--run", "TextOracle.lean"],
                          cwd=root / "formal", env=env, text=True, input="\n".join(inputs)+"\n",
                          capture_output=True)
    if lean.returncode:
        raise RuntimeError(lean.stderr + lean.stdout)
    rows = [json.loads(line) for line in lean.stdout.splitlines()]
    if len(rows) != len(cases):
        raise RuntimeError("incomplete Lean text oracle output")
    invalid = 0
    for i, ((raw, row), model) in enumerate(zip(cases, rows)):
        if model["id"] != i:
            raise RuntimeError("unexpected text fixture identity")
        bad = model.get("invalid") is True
        invalid += bad
        for name in names:
            fn = functions[name]
            extra = [str(row)] if len(fn.params) == 2 else []
            native = subprocess.run([work / name, raw, *extra], capture_output=True)
            try:
                text = input_value(raw.decode("utf-8", "surrogateescape"), "text")
            except SatedError as error:
                if bad and str(error) == "expected valid UTF-8 text" and native.returncode == 2 and (
                        not native.stdout and native.stderr == b"expected valid UTF-8 text\n"):
                    continue
                raise RuntimeError(f"unexpected decoding result for {name} at case {i}") from error
            value = Machine(functions).invoke(fn, [text, row] if extra else [text])
            canonical = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
            if bad or value != model[name] or (native.returncode, native.stdout, native.stderr) != (0, canonical, b""):
                raise RuntimeError(f"text mismatch in {name} at case {i}, bytes={raw.hex()}: "
                                   f"Lean={model}, interpreter={value!r}, native={native}")
    return {"source": source, "vectors": len(cases), "invalid_utf8_vectors": invalid, "entries": names,
            "three_way_calls": len(cases)*len(names)}
