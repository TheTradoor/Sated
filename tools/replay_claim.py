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

MODES = ("control", "digits", "prefix", "both", "cached", "inline")


def adjust(source, mode):
    if mode in ("digits", "both", "cached", "inline"):
        source = source.replace("if (d < (UINT64_C(1) << 48)) {", """uint64_t upper = d >> 32;
    __asm__("" : "+r"(upper));
    if (upper < 65536) {""").replace("if (d <= mask) {", "if (!upper) {")
        # Share this extracted word with both quotient digits.
        source = source.replace("uint64_t next, uint64_t d) {\n    uint64_t dh = d >> 32;",
                                "uint64_t next, uint64_t d, uint64_t dh) {")
        source = source.replace("hi, next, d);", "hi, next, d, upper);")
        source = source.replace("rest, lo & mask, d);", "rest, lo & mask, d, upper);")
    if mode in ("prefix", "both", "cached", "inline"):
        source = source.replace("q > UINT32_MAX", "top >= (d & ~UINT64_C(0xffffffff))")
    if mode in ("cached", "inline"):
        source = source.replace("uint64_t trial = q * (uint32_t)d;",
                                "uint64_t trial = q * low;")
        source = source.replace("uint64_t d, uint64_t dh) {", "uint64_t d, uint64_t dh, uint64_t low) {")
        source = source.replace("uint64_t next = lo >> 32;", """uint64_t low = (uint32_t)d;
    __asm__("" : "+r"(low));
    uint64_t next = lo >> 32;""").replace(", d, upper);", ", d, upper, low);")
    if mode == "inline":
        source = source.replace("SATED_SHARED_RATIOS && !SATED_SBPF_V2", "SATED_SHARED_RATIOS")
    return source


def build(base, mode, platform, out):
    functions = load_project(Path("examples/solana/finance.sated"))
    source = emit_sbpf(functions, functions["dispatch"], version=2, first_tag=9, leaf_tag=11)
    link_sbpf(adjust(source, mode), platform, out, version=2, return_limit=2)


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
    for name in MODES:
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


        for case, ref in [(3, args.baseline), (7, args.baseline / "holdout")]:
            trace_claim(ref, "sated", elf, args.runners,
                        out / f"trace-{case}.csv", case)


if __name__ == "__main__":
    main()
