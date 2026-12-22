"""Measure vault arithmetic and dispatch variants with the locked complete finance runner."""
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

BODY = "Output(1u64,x.a-x.b-x.c-x.d,x.e-x.f-x.g-x.h,0u64,0u64,0u64)"


def vault_source(base, arithmetic):
    # For nonnegative liabilities all partial sums are bounded by the total.
    # A liability sum exceeding a word also exceeds every admitted balance.
    assert base.count(BODY) == 1
    if arithmetic == "sequential":
        return base
    if arithmetic == "interleave":
        return base.replace(BODY, """let a = x.a-x.b;
    let e = x.e-x.f;
    let b = a-x.c;
    let f = e-x.g;
    Output(1u64,b-x.d,f-x.h,0u64,0u64,0u64)""")
    pairs = []
    for a, b, c, d in (("x.a", "x.b", "x.c", "x.d"), ("x.e", "x.f", "x.g", "x.h")):
        if arithmetic == "checked-sum":
            value = f"{a}-({b}+{c}+{d})"
        elif arithmetic == "wide-sum":
            value = f"({a}.u128-({b}.u128+{c}.u128+{d}.u128)).u64"
        else:
            raise ValueError(arithmetic)
        pairs.append(value)
    return base.replace(BODY, f"Output(1u64,{pairs[0]},{pairs[1]},0u64,0u64,0u64)")


def build(base, arithmetic, first, leaf, platform, out):
    with TemporaryDirectory() as tmp:
        source = Path(tmp, "finance.sated")
        source.write_text(vault_source(base, arithmetic))
        functions = load_project(source)
        emitted = emit_sbpf(functions, functions["dispatch"], version=2, first_tag=first, leaf_tag=leaf)
    link_sbpf(emitted, platform, out, version=2, return_limit=2)


def trace_vault(ref, name, elf, runners, destination):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        slot = work / "bin" / name
        slot.mkdir(parents=True)
        shutil.copyfile(elf, slot / "full.so")
        lines = (ref / "full.csv").read_text().splitlines()
        row = next(line for line in lines if line.split(",", 2)[:2] == ["0", "10"])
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
    for arithmetic in ("sequential", "checked-sum", "wide-sum", "interleave"):
        for first, leaf in ((9, 11), (10, 11), (9, 10)):
            name = f"{arithmetic}-{first}-{leaf}"
            out = args.output / name
            out.mkdir(parents=True)
            build(base, arithmetic, first, leaf, args.platform, out)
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
                        if row[0] in ("Vault coverage", "All"):
                            print(name, seed, elf.stat().st_size, *row, flush=True)


    control = args.output / "sequential-9-11" / "program.so"
    trace_vault(args.baseline, "sated", control, args.runners, args.output / "vault-sated.csv")
    # Rootbit's deployed ELF has no section table. Preserve its bytes and
    # disassemble the exact measured file for the accepted entry-to-exit path.
    with (args.output / "rootbit-disassembly.txt").open("w") as stream:
        subprocess.run([args.platform / "llvm/bin/llvm-objdump", "-d",
                        args.baseline / "bin/rootbit/full.so"], stdout=stream, check=True)



if __name__ == "__main__":
    main()
