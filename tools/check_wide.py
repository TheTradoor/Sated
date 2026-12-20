"""Compare wide arithmetic and typed list cases with Lean and production native CLIs."""
from collections import Counter
from itertools import product
import os
import random
import shutil
import subprocess

from sated.__main__ import input_value
from sated.checker import load
from sated.native import emit
from sated.runtime import Fault, Machine, display


def cases():
    edges = (0, 1, 2, 15, 127, 128, 254, 255, 256, 257, 32767, 32768, 65534, 65535)
    rng = random.Random(401)
    pairs = list(product(edges, repeat=2))
    pairs.extend((rng.randrange(65536), rng.randrange(65536)) for _ in range(64))
    for name in ("add_word", "sub_word", "mul_word", "div_word", "rem_word"):
        for a, b in pairs:
            yield name, [str(a), str(b)]
    for x in range(256):
        yield "widen_byte", [str(x)]
    for x in edges:
        yield "narrow_word", [str(x)]
    lists = [(), (0,), (65535,), (200, 180, 260), (65534, 1), (65535, 0, 1),
             (1, 65535), (0,) * 255, (257,) * 255, (258,) * 255]
    for _ in range(48):
        maximum = rng.choice((100, 1024, 65536))
        lists.append(tuple(rng.randrange(maximum) for _ in range(rng.randrange(1, 32))))
    for xs in lists:
        arg = display(xs)
        yield "total_attendance", [arg]
        yield "list_size", [arg]
        for i in sorted({0, len(xs) // 2, max(0, len(xs)-1), len(xs), len(xs)+1, 65535}):
            yield "attendance_at", [arg, str(i)]
    for name, xs in (("bool_at", (False, True)), ("byte_at", (255, 0, 128))):
        for length in range(len(xs) + 1):
            for i in (0, 1, 2, 3, 255, 65535):
                yield name, [display(xs[:length]), str(i)]


FAULTS = {"u16 overflow": "overflow", "u8 overflow": "overflow",
          "u16 underflow": "underflow", "division by zero": "division-by-zero",
          "remainder by zero": "remainder-by-zero", "list index out of bounds": "bounds"}


def check_wide(root, work, pin):
    paths = (root / "formal/WideCases.sated", root / "examples/attendance.sated")
    functions = load("\n".join(p.read_text() for p in paths))
    vectors = list(cases())
    keys = ["\t".join([name, *args]) for name, args in vectors]
    env = {**os.environ, "LEAN_PATH": str(work), "ELAN_TOOLCHAIN": pin}
    env.pop("LEAN_SYSROOT", None)
    lean = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", "--run", "WideOracle.lean"],
                          cwd=root / "formal", env=env, input="\n".join(keys) + "\n",
                          capture_output=True, text=True)
    rows = lean.stdout.splitlines()
    if lean.returncode or len(rows) != len(vectors):
        raise RuntimeError(f"invalid Lean wide oracle output ({len(rows)} rows): {lean.stderr or lean.stdout[:200]}")
    for name in dict.fromkeys(name for name, _ in vectors):
        code = work / f"{name}.c"
        code.write_text(emit(functions, functions[name]))
        subprocess.run([shutil.which("cc"), "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-pedantic", str(code), "-o", str(work / name)], check=True)
    counts = Counter()
    outcomes = Counter()
    for (name, args), key, row in zip(vectors, keys, rows, strict=True):
        fn = functions[name]
        values = [input_value(s, ty) for s, (_, ty) in zip(args, fn.params, strict=True)]
        try:
            result = Machine(functions).invoke(fn, values)
            expected = (0, display(result) + "\n", "")
            observed = "ok/" + display(result)
        except Fault as e:
            observed = FAULTS[str(e)]
            expected = (1, "", f"source:{e.at.line}:{e.at.column}: {e}\n")
        native = subprocess.run([work / name, *args], capture_output=True, text=True)
        if row != key + "\t" + observed or (native.returncode, native.stdout, native.stderr) != expected:
            raise RuntimeError(f"{key}: Lean={row}, interpreter={expected}, native={native}")
        counts[name] += 1
        outcomes[observed.split("/")[0]] += 1
    return {"three_way_calls": len(rows), "by_function": dict(counts), "outcomes": dict(outcomes),
            "coverage": "Boundary cases and deterministic generated inputs; all 256 byte widenings."}
