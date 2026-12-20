"""Trace fee schedules by mode and effective exponent width on the pinned release corpus."""
from collections import defaultdict
import json
import os
from pathlib import Path

from profile_liquidity import pinned_rows, profile_arguments, profile_program, trace_batch


def schedule_group(row):
    _, _, mode, _, cap, period, _, start, now, *_ = map(int, row.split(b","))
    if mode != 2 or period == 0:
        return ("fixed", "linear", "exponential bypass")[mode], None
    exponent = cap if now < start else min(cap, (now - start) // period)
    return "exponential", exponent.bit_length()


def main():
    args = profile_arguments(__doc__).parse_args()
    target = Path(os.environ.get("CARGO_TARGET_DIR", args.replay / "target")).resolve()
    groups = defaultdict(list)
    for row in pinned_rows(args.replay, b"8"):
        groups[schedule_group(row)].append(row)
    if sum(map(len, groups.values())) != 10000:
        raise ValueError("expected 10,000 fee schedule inputs")
    with profile_program(args) as (folder, digest):
        results = []
        for (mode, bits), rows in sorted(groups.items()):
            # Deterministic, even spacing within each group, including sparse bit lengths.
            n = min(len(rows), 50)
            sample = [rows[i * len(rows) // n] for i in range(n)]
            stats = trace_batch(folder, target, sample)
            results.append({"mode": mode, "exponent_bits": bits, "population": len(rows), **stats})
        print(json.dumps({"elf_sha256": digest, "groups": results}, indent=2))


if __name__ == "__main__":
    main()
