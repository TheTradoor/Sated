"""Build experimental dispatch layouts from the same complete sBPF v2 program."""
import argparse
from itertools import groupby
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sated.modules import load_project
from sated.sbpf import emit_sbpf, link_sbpf


def range_tree(word, cases, hot, *, upper, coalesce):
    runs = []
    for name, group in groupby(cases, key=lambda case: case[1]):
        tags = [tag for tag, _ in group]
        assert all(b == a + 1 or (b == a + 2 and a + 1 == hot)
                   for a, b in zip(tags, tags[1:]))
        runs.append((tags[0], tags[-1], name))

    if not coalesce:
        runs = [(tag, tag, name) for tag, name in cases]

    def emit(ranges, low, high):
        if len(ranges) == 1:
            first, last, name = ranges[0]
            checks = []
            if low < first and not low == hot == first - 1:
                checks.append(f"{word} < UINT64_C({first})")
            if high > last and not high == hot == last + 1:
                checks.append(f"{word} > UINT64_C({last})")
            guard = "if (" + " || ".join(checks) + ") return 1; " if checks else ""
            return f"{guard}return {name}(buf);"
        middle = (len(ranges) + int(upper)) // 2
        pivot = ranges[middle - 1][1]
        left = emit(ranges[:middle], low, pivot)
        right = emit(ranges[middle:], pivot + 1, high)
        return f"if ({word} <= UINT64_C({pivot})) {{ {left} }} else {{ {right} }}"

    return emit(runs, 0, (1 << 64) - 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    functions = load_project("examples/solana/finance.sated")
    for name, upper, coalesce in [("lower", False, True), ("upper", True, True),
                                  ("upper-single", True, False)]:
        out = args.output / name
        out.mkdir(parents=True)
        with patch("sated.sbpf.balanced_cases",
                   lambda w, c, h: range_tree(w, c, h, upper=upper, coalesce=coalesce)):
            source = emit_sbpf(functions, functions["dispatch"], version=2)
        link_sbpf(source, args.platform.resolve(), out.resolve(), version=2)


if __name__ == "__main__":
    main()
