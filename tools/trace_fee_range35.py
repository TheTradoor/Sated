"""Inspect the original largest paired gap and a zero-period-count power control."""
import json
import os
from pathlib import Path

from profile_liquidity import profile_arguments, profile_program, trace_batch


def main():
    args = profile_arguments(__doc__).parse_args()
    # 9401 is the worst original case. The control takes the exponential path
    # with k=0, which exercises the unchanged accumulator on every fold step.
    lines = [line for line in (args.replay / "full.csv").read_bytes().splitlines()
             if line.split(b",", 2)[1] == b"8"]
    control = None
    for line in lines:
        case, _, mode, _, cap, period, _, start, now, *_ = map(int, line.split(b","))
        if mode == 2 and period and (cap == 0 or start <= now < start + period):
            control = case
            break
    if control is None:
        raise ValueError("expected an exponential k=0 case")
    with profile_program(args) as (folder, digest):
        report = {"elf_sha256": digest, "cases": {}}
        for case in (control, 9401):
            report["cases"][case] = trace_batch(folder, Path(os.environ["CARGO_TARGET_DIR"]), [lines[case]])
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
