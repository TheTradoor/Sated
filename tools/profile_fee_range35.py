"""Join opcode 8 inputs and paired CU receipts, grouping by mode and effective periods."""
import csv
import hashlib
from collections import defaultdict
from pathlib import Path
import sys

from score_rootbit35 import p95, read

INPUT_SHA = "12f6deb263de36b2832c680dd93c91c6ef630eb840701dd64e9e162fc0191c0a"
ROOTBIT_SHA = "73031dbd5e6e939e7edc514c0b6c6fad546c146a3b949501f405e206a0cc4c38"


def profile(folder):
    for name, expected in (("full.csv", INPUT_SHA), ("rootbit.csv", ROOTBIT_SHA)):
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"unexpected {name} digest")
    rb, sat = (read(folder, name)[7] for name in ("rootbit", "sated"))
    groups = defaultdict(list)
    count = 0
    with (folder / "full.csv").open() as stream:
        for row in csv.reader(stream):
            if row[1] != "8":
                continue
            case, _, mode, _, cap, period, _, start, now = map(int, row[:9])
            if count != case:
                raise ValueError("unexpected case order")
            count += 1
            k = cap if period == 0 or now < start else min(cap, (now - start) // period)
            label = ("fixed", "linear", "exponential")[mode]
            for key in (("all", "all", 0), ("mode", label, 0), ("bits", label, k.bit_length()),
                        ("periods", label, k)):
                groups[key].append(case)
    if count != 10000:
        raise ValueError("incomplete fee corpus")
    with (folder / "fee-profile.csv").open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(("group", "mode", "period_key", "cases", "rootbit_total", "sated_total",
                         "gap_total", "rootbit_p95", "sated_p95", "max_gap", "max_gap_case"))
        for (group, mode, period_key), cases in sorted(groups.items()):
            root = [rb[i] for i in cases]
            sated = [sat[i] for i in cases]
            worst = max(cases, key=lambda i: sat[i] - rb[i])
            writer.writerow((group, mode, period_key, len(cases), sum(root), sum(sated),
                             sum(sated)-sum(root), p95(root), p95(sated), sat[worst]-rb[worst], worst))


if __name__ == "__main__":
    profile(Path(sys.argv[1]))
