"""Score the two accepted lanes from Rootbit's unchanged decisions runner."""
import csv
from pathlib import Path
from statistics import mean
import sys

NAMES = ("Wallet allowance", "Receipt claim", "Input-fee swap", "Output-fee swap",
         "Add liquidity", "Remove liquidity", "Pump purchase", "Fee schedule",
         "Vesting", "Vault coverage", "Rent transition", "Compute budget",
         "Leader priority", "Block admission")


def read(folder, name):
    size = (folder / "bin" / name / "full.so").stat().st_size
    ops = [[] for _ in NAMES]
    with (folder / f"{name}.csv").open() as stream:
        for row in csv.DictReader(stream):
            op = int(row["operation"])
            if not 1 <= op <= len(ops):
                raise ValueError(f"invalid operation {op}")
            group = ops[op - 1]
            if (row["impl"] != name or row["group"] != "full" or int(row["bytes"]) != size
                    or int(row["case"]) != len(group) or int(row["cu"]) <= 0):
                raise ValueError(f"invalid observation: {row}")
            group.append(int(row["cu"]))
    if any(len(group) != 10000 for group in ops):
        raise ValueError("expected 10,000 cases per operation")
    return ops


def p95(values):
    return sorted(values)[(95 * len(values) + 99) // 100 - 1]


def score(folder):
    rb, sat = (read(folder, name) for name in ("rootbit", "sated"))
    with (folder / "summary.csv").open("w") as stream:
        out = csv.writer(stream)
        out.writerow(("operation", "rootbit_mean", "sated_mean", "rootbit_p95", "sated_p95",
                      "sated_wins", "ties", "sated_losses"))
        for name, r, s in [*zip(NAMES, rb, sat), ("All", sum(rb, []), sum(sat, []))]:
            wins = sum(y < x for x, y in zip(r, s))
            ties = sum(y == x for x, y in zip(r, s))
            out.writerow((name, mean(r), mean(s), p95(r), p95(s), wins, ties, len(s)-wins-ties))


if __name__ == "__main__":
    score(Path(sys.argv[1]))
