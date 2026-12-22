"""Replay selector specialization against the two verified production corpora."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

from profile_dispatch_ranges import range_tree
from score_rootbit35 import score
from sated.modules import load_project
from sated.sbpf import balanced_cases, bounded_arms, emit_sbpf, link_sbpf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("platform", "production", "runners", "edges", "output"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve())
    args = parser.parse_args()
    functions = load_project("examples/solana/finance.sated")
    for name, use_upper, vesting_first in [
        ("current-high", False, False), ("vesting-upper-high", True, True),
        ("vesting-lower-high", False, True)
    ]:
        build = args.output / name
        build.mkdir(parents=True)

        def dispatch(entry, words):
            word, hot, arms = bounded_arms(entry, words)
            return word, 9 if vesting_first else hot, arms

        def layout(word, cases, hot):
            if use_upper:
                return range_tree(word, cases, hot, upper=True, coalesce=False)
            return balanced_cases(word, cases, hot)

        with patch("sated.sbpf.bounded_arms", dispatch), patch("sated.sbpf.balanced_cases", layout):
            source = emit_sbpf(functions, functions["dispatch"], version=2, specialize_selector=True)
        link_sbpf("#define SATED_HIGH_PRODUCT_CHECK 1\n" + source, args.platform, build, version=2)
        elf = build / "program.so"
        print(name, elf.stat().st_size, hashlib.sha256(elf.read_bytes()).hexdigest(), flush=True)
        subprocess.run([args.runners / "sated_accounts", elf, args.edges], check=True)
        for seed, ref in [("350035", args.production), ("3763404382", args.production / "holdout")]:
            out = build / seed
            for impl in ("sated", "rootbit"):
                (out / "bin" / impl).mkdir(parents=True)
            shutil.copyfile(elf, out / "bin/sated/full.so")
            for path in ["full.csv", "bin/rootbit/full.so"]:
                shutil.copyfile(ref / path, out / path)
            for impl in ("sated", "rootbit"):
                with (out / f"{impl}.csv").open("w") as stream:
                    subprocess.run([args.runners / "decisions", "--full", impl], cwd=out,
                                   stdout=stream, check=True)
            if (out / "rootbit.csv").read_bytes() != (ref / "rootbit.csv").read_bytes():
                sys.exit("Rootbit observations differ from production replay")
            score(out)
            print(name, seed, (out / "summary.csv").read_text().splitlines()[-1], flush=True)


if __name__ == "__main__":
    main()
