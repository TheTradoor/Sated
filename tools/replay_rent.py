"""Measure rent source and dispatch variants with the locked complete finance runner."""
import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sated.modules import load_project
from sated.sbpf import balanced_cases, emit_sbpf, link_sbpf
from score_rootbit35 import score

OLD = """let old = (128u64+x.b)*x.e*x.f;
    let fresh = (128u64+x.d)*x.e*x.f;"""
RATE = """let rate = x.e*x.f;
    let old = (128u64+x.b)*rate;
    let fresh = (128u64+x.d)*rate;"""
ALLOWED = "x.c == 0u64 || x.c >= fresh || (x.b == x.d && x.c <= x.a && x.a < old)"
# Under the same-size condition the old and fresh exemption thresholds coincide.
REORDER = "x.c >= fresh || x.c == 0u64 || (x.a < fresh && x.c <= x.a && x.b == x.d)"


# A zero rate makes every account funded. For a positive rate, equal rent
# thresholds imply equal lengths. Comparing the outputs can free both lengths.
THRESHOLD = "x.c >= fresh || x.c == 0u64 || (old == fresh && x.c <= x.a && x.a < old)"
FLOOR = "x.c >= fresh || x.c <= (if old == fresh && x.a < old { x.a } else { 0u64 })"


def layout(mode, word, cases, hot):
    if mode == "normal":
        return balanced_cases(word, cases, hot)
    rent = dict(cases)[11]
    others = [(key, fn) for key, fn in cases if key != 11]
    first = f"if ({word} == UINT64_C(11)) return {rent}(buf); "
    if mode == "second":
        return first + balanced_cases(word, others, hot)
    pivot = 6 if mode in ("pivot6", "right") else 7
    left = [(key, fn) for key, fn in others if key <= pivot]
    right = [(key, fn) for key, fn in others if key > pivot]
    if mode == "right":
        middle = [(key, fn) for key, fn in right if key <= 10]
        tail = [(key, fn) for key, fn in right if key > 10]
        high_arm = (f"if ({word} <= UINT64_C(10)) {{ {balanced_cases(word, middle, hot, low=7, high=10)} }} "
                    f"else {{ {first}{balanced_cases(word, tail, hot, low=11)} }}")
    else:
        high_arm = first + balanced_cases(word, right, hot, low=pivot+1)
    return (f"if ({word} <= UINT64_C({pivot})) {{ {balanced_cases(word, left, hot, high=pivot)} }} "
            f"else {{ {high_arm} }}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("platform", "baseline", "runners", "edges", "output"):
        parser.add_argument(key, type=lambda x: Path(x).resolve())
    args = parser.parse_args()
    base = Path("examples/solana/finance.sated").read_text()
    assert base.count(OLD) == base.count(ALLOWED) == 1
    for name, mode, fresh_first, reverse in [
        ("staged-right", "right", False, False), ("staged-reverse", "right", False, True),
        ("staged-fresh", "right", True, False), ("staged-normal", "normal", False, False),
        ("staged6", "pivot6", False, False), ("staged6-fresh", "pivot6", True, True),
    ]:
        single_first = True
        allowed = THRESHOLD if not reverse else THRESHOLD.replace("x.c <= x.a && x.a < old", "x.a < old && x.c <= x.a")
        out = args.output / name
        out.mkdir(parents=True)
        with TemporaryDirectory() as tmp:
            source = Path(tmp, "finance.sated")
            # Each path checks the multiplier before using its rate. Only the
            # admitted inputs 1 and 2 reach the threshold products.
            double = "fn twice(e:u64, f:u64)->u64 requires f == 2u64; { e+e }"
            single = "fn once(e:u64, f:u64)->u64 requires f == 1u64; { e }"
            if single_first:
                factor = "if x.f == 1u64 { x.e } else { twice(x.e,x.f) }"
                helper = double
            else:
                factor = "if x.f == 2u64 { x.e+x.e } else { once(x.e,x.f) }"
                helper = single
            text = base.replace("fn rent(", helper + "\nfn rent(")
            text = text.replace("    requires x.f == 1u64 || x.f == 2u64;\n", "")
            text = text.replace(OLD, RATE.replace("x.e*x.f", factor)).replace(ALLOWED, allowed)
            if single_first is None:
                text = base.replace(OLD, RATE).replace(ALLOWED, allowed)
            # Validate each size directly before using it and release it once
            # the threshold is computed. No output is committed before success.
            quote = "fn quote_size(n:u64, r:u64)->u64 requires n <= 10485760u64; { (128u64+n)*r }"
            text = text.replace("fn rent(", quote + "\nfn rent(")
            text = text.replace("x.b <= 10485760u64 && x.d <= 10485760u64 && x.e", "x.e")
            before = "let old = (128u64+x.b)*rate;\n    let fresh = (128u64+x.d)*rate;"
            pair = ["let old = quote_size(x.b,rate);", "let fresh = quote_size(x.d,rate);"]
            assert before in text
            text = text.replace(before, "\n    ".join(reversed(pair) if fresh_first else pair))
            source.write_text(text)
            functions = load_project(source)
            with patch("sated.sbpf.balanced_cases", lambda w, c, h: layout(mode, w, c, h)):
                emitted = emit_sbpf(functions, functions["dispatch"], version=2, first_tag=9)
        link_sbpf(emitted, args.platform, out, version=2)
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
                    if row[0] in ("Rent transition", "All"):
                        print(name, seed, elf.stat().st_size, *row, flush=True)


if __name__ == "__main__":
    main()
