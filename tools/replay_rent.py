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
    left = [(key, fn) for key, fn in others if key <= 7]
    right = [(key, fn) for key, fn in others if key > 7]
    return (f"if ({word} <= UINT64_C(7)) {{ {balanced_cases(word, left, hot, high=7)} }} "
            f"else {{ {first}{balanced_cases(word, right, hot, low=8)} }}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("platform", "baseline", "runners", "edges", "output"):
        parser.add_argument(key, type=lambda x: Path(x).resolve())
    args = parser.parse_args()
    base = Path("examples/solana/finance.sated").read_text()
    assert base.count(OLD) == base.count(ALLOWED) == 1
    for name, single_first, allowed, mode, fuse_vest in [
        ("single-normal", True, THRESHOLD, "normal", False),
        ("double-normal", False, THRESHOLD, "normal", False),
        ("single-second", True, THRESHOLD, "second", False),
        ("single-floor", True, FLOOR, "normal", False),
        ("double-second", False, THRESHOLD, "second", False),
        ("joint-second", True, THRESHOLD, "second", True),
        ("joint-regional", True, THRESHOLD, "regional", True),
    ]:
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
            if fuse_vest:
                term = "(if x.b > 0u64 { min64(x.e,(x.f-x.a)/x.b) } else { x.e })"
                text = text.replace("x.c + " + term + " * x.d",
                                    "(x.c.u128 + " + term + ".u128 * x.d.u128).u64")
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
