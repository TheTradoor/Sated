"""Compare complete finance replays with the previously measured production dispatcher."""
import argparse
import csv
import filecmp
from pathlib import Path
from statistics import mean
import sys

from score_rootbit35 import NAMES, p95, read


def with_total(operations):
    return [*operations, sum(operations, [])]


def audit(production, experiments, out):
    out.writerow(("candidate", "seed", "sated_bytes", "rootbit_bytes", "operation",
                  "rootbit_mean", "sated_mean", "rootbit_p95", "sated_p95",
                  "sated_wins", "ties", "sated_losses", "prior_wins_lost"))
    for experiment in experiments:
        for seed in ("350035", "3763404382"):
            base = production / seed
            rootbit = with_total(read(base, "rootbit"))
            previous = with_total(read(base, "sated"))
            rb_size = (base / "bin/rootbit/full.so").stat().st_size
            for candidate in sorted(experiment.iterdir()):
                if not candidate.is_dir():
                    continue
                run = candidate / seed
                for path in ("full.csv", "bin/rootbit/full.so", "rootbit.csv"):
                    if not filecmp.cmp(base / path, run / path, shallow=False):
                        raise ValueError(f"{run / path} differs from the production replay")
                measured_elf = run / "bin/sated/full.so"
                if not filecmp.cmp(candidate / "program.so", measured_elf, shallow=False):
                    raise ValueError(f"{measured_elf} differs from the candidate build")
                sat_size = measured_elf.stat().st_size
                current = with_total(read(run, "sated"))
                for name, rb, prev, sat in zip((*NAMES, "All"), rootbit, previous, current, strict=True):
                    wins = sum(s < r for s, r in zip(sat, rb, strict=True))
                    ties = sum(s == r for s, r in zip(sat, rb, strict=True))
                    lost = sum(p < r <= s for p, r, s in zip(prev, rb, sat, strict=True))
                    out.writerow((candidate.name, seed, sat_size, rb_size, name, mean(rb), mean(sat),
                                  p95(rb), p95(sat), wins, ties, len(rb) - wins - ties, lost))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("production", type=Path, help="production candidate directory with both seed folders")
    parser.add_argument("experiments", type=Path, nargs="+", help="extracted experiment directories")
    args = parser.parse_args()
    audit(args.production, args.experiments, csv.writer(sys.stdout, lineterminator="\n"))
