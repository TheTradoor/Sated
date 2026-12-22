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

REFUND = """if x.a <= 4294967295u64 && x.b-x.c <= 4294967295u64 {
            x.a*(x.b-x.c)/x.b
        } else { ratios(x.a,x.b-x.c,x.b) }"""
SPLIT = """fn fraction40(a:u64, b:u64, d:u64)->u64 {
    let n = a.u128*b.u128;
    let top = (n/65536u128).u64;
    let low = (n%65536u128).u64;
    (top/d)*65536u64+((top%d)*65536u64+low)/d
}
"""


def build(base, mode, platform, out):
    with TemporaryDirectory() as tmp:
        source = Path(tmp, "finance.sated")
        source.write_text(base)
        functions = load_project(source)
        emitted = emit_sbpf(functions, functions["dispatch"], version=2, first_tag=9, leaf_tag=11)
    # For a 24-bit low digit, a high word below 2^24 gives a word-sized
    # prefix. A divisor at most 2^40 keeps the appended remainder in a word.
    width = 20 if mode == "digit20" else 24
    cutoff = 64 - width
    guard = (f"d <= (UINT64_C(1) << {cutoff}) && hi < (UINT64_C(1) << {width})")
    if mode == "high-first":
        guard = "hi < (UINT64_C(1) << 24) && d <= (UINT64_C(1) << 40)"
    shift = f"""if ({guard}) {{
            uint64_t top = (hi << {cutoff}) | (lo >> {width});
            uint64_t q = top / d;
            uint64_t rest = (sated_word_remainder(top, d) << {width}) | (lo & ((UINT64_C(1) << {width}) - 1));
            return (q << {width}) | (rest / d);
        }}
        """
    before = "if (hi <= mask) {"
    if mode == "early":
        before = "if (d <= mask) {"
    if mode != "baseline":
        assert emitted.count(before) == 1
        emitted = emitted.replace(before, shift + before)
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
    for name in ("baseline", "digit24", "digit20", "early", "high-first"):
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
