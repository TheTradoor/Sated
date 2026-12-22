"""Measure receipt refund and ratio variants with the locked complete finance runner."""
import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import os
import struct

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sated.modules import load_project
from sated.sbpf import emit_sbpf, link_sbpf
from score_rootbit35 import score

FRACTION = """fn fraction21(high:u64, low:u64, units:u64, raised:u64)->u64 {
    let radix = 2097152u64;
    let product = high * units;
    (product / raised) * radix + ((product % raised) * radix + low * units) / raised
}
"""


def claim_source(base, mode):
    if mode == "control":
        return base
    start = base.index("fn claim(")
    body = base.index("{", start) + 1
    end = base.index("\n}", body)
    fallback = base[body:end].strip()
    refund = "fraction21(high, low, x.b-x.c, x.b)"
    if mode == "zero":
        refund = "if x.c == x.b { 0u64 } else { " + refund + " }"
    fast = f"""
    fn small_claim(x:Input)->Output {{
        let high = x.a / 2097152u64;
        let low = x.a % 2097152u64;
        let payout = x.a * (x.d / x.b) + fraction21(high, low, x.d % x.b, x.b);
        Output(1u64, payout, {refund}, 0u64, 0u64, 0u64)
    }}\n"""
    dispatch = f"\n    if x.b < 4398046511104u64 {{ small_claim(x) }} else {{ {fallback} }}"
    return base[:start] + FRACTION + fast + base[start:body] + dispatch + base[end:]


def build(base, mode, platform, out):
    with TemporaryDirectory() as tmp:
        source = Path(tmp, "finance.sated")
        source.write_text(claim_source(base, mode))
        functions = load_project(source)
        emitted = emit_sbpf(functions, functions["dispatch"], version=2, first_tag=9, leaf_tag=11)
    link_sbpf(emitted, platform, out, version=2, return_limit=2)


def trace_claim(ref, name, elf, runners, destination, case):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        slot = work / "bin" / name
        slot.mkdir(parents=True)
        shutil.copyfile(elf, slot / "full.so")
        lines = (ref / "full.csv").read_text().splitlines()
        row = next(line for line in lines if line.split(",", 2)[:2] == [str(case), "2"])
        (work / "full.csv").write_text(row + "\n")
        trace = work / "trace"
        trace.mkdir()
        env = {k: v for k, v in os.environ.items() if k != "SBF_TRACE_FILTER"}
        result = subprocess.check_output([runners / "decisions", "--full", name], cwd=work,
                                         env={**env, "SBF_TRACE_DIR": str(trace)}, text=True)
        [obs] = csv.DictReader(result.splitlines())
        [regs] = trace.glob("*.regs")
        insns = regs.with_suffix(".insns").read_bytes()
        pcs = list(struct.iter_unpack("<88xQ", regs.read_bytes()))
        assert len(insns) == 8 * len(pcs) == 8 * int(obs["cu"])
        with destination.open("w") as stream:
            out = csv.writer(stream)
            out.writerow(("step", "pc", "instruction_le"))
            for i, (pc,) in enumerate(pcs):
                out.writerow((i, pc, insns[i*8:i*8+8].hex()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("platform", "baseline", "runners", "edges", "output"):
        parser.add_argument(key, type=lambda x: Path(x).resolve())
    args = parser.parse_args()
    base = Path("examples/solana/finance.sated").read_text()
    for name in ("control", "shared", "zero"):
        out = args.output / name
        out.mkdir(parents=True)
        build(base, name, args.platform, out)
        elf = out / "program.so"
        subprocess.run([args.runners / "sated_accounts", elf, args.edges], check=True)
        for seed, ref in [(350035, args.baseline), (3763404382, args.baseline / "holdout")]:
            folder = out / str(seed)
            for impl in ["sated", "rootbit"]:
                (folder / "bin" / impl).mkdir(parents=True)
            shutil.copyfile(elf, folder / "bin/sated/full.so")
            for f in ["full.csv", "bin/rootbit/full.so"]:
                shutil.copyfile(ref / f, folder / f)
            for impl in ["rootbit", "sated"]:
                with (folder / f"{impl}.csv").open("w") as f:
                    subprocess.run([args.runners / "decisions", "--full", impl], cwd=folder, stdout=f, check=True)
            if (ref / "rootbit.csv").read_bytes() != (folder / "rootbit.csv").read_bytes():
                raise ValueError("reference lane changed")
            score(folder)
            with (folder / "summary.csv").open() as f:
                for row in csv.reader(f):
                    if row[0] in ("Receipt claim", "All"):
                        print(name, seed, elf.stat().st_size, *row, flush=True)


        for case in (0, 4):
            trace_claim(args.baseline, "sated", elf, args.runners,
                        out / f"trace-{case}.csv", case)


if __name__ == "__main__":
    main()
