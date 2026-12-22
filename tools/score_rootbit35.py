"""Score the two accepted lanes from Rootbit's unchanged decisions runner."""
import argparse
import csv
from pathlib import Path
from statistics import mean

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


def score(folder, *, require_wins=(), require_overall=False, require_linear_fee_wins=False,
          require_fixed_fee_wins=False):
    rb, sat = (read(folder, name) for name in ("rootbit", "sated"))
    with (folder / "summary.csv").open("w") as stream:
        out = csv.writer(stream)
        out.writerow(("operation", "rootbit_mean", "sated_mean", "rootbit_p95", "sated_p95",
                      "sated_wins", "ties", "sated_losses"))
        for name, r, s in [*zip(NAMES, rb, sat), ("All", sum(rb, []), sum(sat, []))]:
            wins = sum(y < x for x, y in zip(r, s))
            ties = sum(y == x for x, y in zip(r, s))
            out.writerow((name, mean(r), mean(s), p95(r), p95(s), wins, ties, len(s)-wins-ties))

    for opcode in require_wins:
        if any(s >= r for s, r in zip(sat[opcode - 1], rb[opcode - 1], strict=True)):
            raise ValueError(f"{NAMES[opcode - 1]} needs strictly fewer CU on every pair")
    modes = {}
    if require_linear_fee_wins:
        modes["1"] = "linear"
    if require_fixed_fee_wins:
        modes["0"] = "fixed"
    if modes:
        with (folder / "full.csv").open() as stream:
            fee_inputs = (row for row in csv.reader(stream) if row[1] == "8")
            seen_modes = set()
            for case, (row, r, s) in enumerate(zip(fee_inputs, rb[7], sat[7], strict=True)):
                if int(row[0]) != case:
                    raise ValueError("fee input and observation case IDs differ")
                if row[2] in modes:
                    seen_modes.add(row[2])
                    if s >= r:
                        raise ValueError(f"{modes[row[2]]} fee case {case}: Sated {s}, Rootbit {r}")
            if seen_modes != modes.keys():
                raise ValueError("missing inputs for a required fee mode")
    if require_overall:
        all_rb, all_sat = sum(rb, []), sum(sat, [])
        if sum(all_sat) >= sum(all_rb) or p95(all_sat) >= p95(all_rb):
            raise ValueError("expected strict overall mean and P95 wins")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--require-wins", nargs="+", type=int, choices=range(1, len(NAMES) + 1), default=[])
    parser.add_argument("--require-overall", action="store_true")
    parser.add_argument("--require-linear-fee-wins", action="store_true")
    parser.add_argument("--require-fixed-fee-wins", action="store_true")
    args = parser.parse_args()
    score(args.folder, require_wins=args.require_wins, require_overall=args.require_overall,
          require_linear_fee_wins=args.require_linear_fee_wins, require_fixed_fee_wins=args.require_fixed_fee_wins)
