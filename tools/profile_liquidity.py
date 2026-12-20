"""Attribute opcode 5's guest instruction counts in the pinned Rootbit LiteSVM replay."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sated.sbpf import link_sbpf

RELEASE_INPUTS = "8beb6f126bbaf3a515ae319af1f960999f9432c462590899eccfab8c0921f176"
EMIT = """
from sated.modules import load_project
from sated.sbpf import emit_sbpf
f = load_project("examples/solana/finance.sated")
print(emit_sbpf(f, f["dispatch"]))
"""


def profile_traces(folder, rows, cu):
    names = {}
    for line in (folder / "link.map").read_text().splitlines()[1:]:
        address, _, size, align, symbol = line.split(maxsplit=4)
        address = int(address, 16)
        if address >= 1 << 32 and align == "1" and not symbol.startswith("."):
            start = (address - (1 << 32)) // 8
            names.update(dict.fromkeys(range(start, start + int(size, 16)//8), symbol))

    visits, inclusive, calls = Counter(), Counter(), Counter()
    files = list((folder / "trace").glob("*.regs"))
    for path in files:
        stack = []
        parent = None
        prev = None
        opcodes = path.with_suffix(".insns").read_bytes()[::8]
        pcs = struct.iter_unpack("<88xQ", path.read_bytes())
        for (pc,), opcode in zip(pcs, opcodes, strict=True):
            if prev == 0x85:  # direct sBPF call
                stack.append(parent)
            elif prev == 0x95:  # return
                parent = stack.pop()
            symbol = names[pc]
            if parent is None and symbol in ("__udivti3", "sated_div_u128", "sated_div_pair"):
                parent = symbol
                calls[parent] += 1
            visits[symbol] += 1
            if parent:
                inclusive[parent] += 1
            prev = opcode
        if stack:
            raise ValueError("unbalanced guest call trace")
    if len(files) != len(rows) or sum(visits.values()) != cu:
        raise ValueError("register traces do not account for every measured CU")
    return {"cases": len(rows), "cu": cu, "exclusive_instructions": visits,
            "division_helper_calls": calls, "inclusive_division_helper_instructions": inclusive}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path, help="directory produced by test_sbpf.sh")
    parser.add_argument("--checkout", type=Path, default=ROOT, help="Sated revision to profile")
    parser.add_argument("--elf", type=Path, help="measured deployment ELF for the selected revision")
    args = parser.parse_args()
    platform = Path(os.environ["SATED_PLATFORM_TOOLS"]).resolve()
    target = Path(os.environ.get("CARGO_TARGET_DIR", args.replay / "target")).resolve()
    vectors = (args.replay / "full.csv").read_bytes()
    if hashlib.sha256(vectors).hexdigest() != RELEASE_INPUTS:
        raise ValueError("expected the pinned release corpus")
    rows = [line for line in vectors.splitlines() if line.split(b",", 2)[1] == b"5"][::101]
    measured = (args.elf or args.replay / "bin/c/full.so").read_bytes()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # Import the frontend from the requested checkout, even if another Sated is installed.
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "SBF_TRACE_FILTER")}
        source = subprocess.check_output([sys.executable, "-c", EMIT], cwd=args.checkout, env=env, text=True)
        link_sbpf(source, platform, folder, symbol_map=True)
        if (folder / "program.so").read_bytes() != measured:
            raise ValueError("profile build differs from the measured deployment ELF")
        slot = folder / "bin/c"
        slot.mkdir(parents=True)
        (folder / "full.so").rename(slot / "full.so")
        (folder / "full.csv").write_bytes(b"\n".join(rows) + b"\n")
        output = subprocess.check_output([target / "release/decisions", "--full", "c"], cwd=folder,
                                         env={**env, "SBF_TRACE_DIR": "trace"}, text=True)
        report = profile_traces(folder, rows, sum(int(r["cu"]) for r in csv.DictReader(output.splitlines())))
        report["elf_sha256"] = hashlib.sha256(measured).hexdigest()
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
