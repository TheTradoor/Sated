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
THRESHOLD = "x.c >= fresh || x.c == 0u64 || (old == fresh && x.c <= x.a && x.a < old)"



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
    for mode in ("right", "normal", "pivot6"):
        for arithmetic in ("product", "shift", "shift-wide"):
            name = f"{mode}-{arithmetic}"
            out = args.output / name
            out.mkdir(parents=True)
            emitted = build(base, mode, arithmetic)
            link_sbpf(emitted, args.platform, out, version=2)
            replay(args, name, out)


def build(base, mode, arithmetic):
    # Both guards dominate the single checked product in this helper.
    helper = ("fn scaled_rate(e:u64, f:u64)->u64 "
              "requires e <= 4294967295u64; requires f == 1u64 || f == 2u64; { e*f }")
    source = base.replace("fn rent(", helper + "\nfn rent(")
    source = source.replace(" && x.e <= 4294967295u64;\n    requires x.f == 1u64 || x.f == 2u64;", ";")
    source = source.replace(OLD, RATE.replace("x.e*x.f", "scaled_rate(x.e,x.f)"))
    source = source.replace(ALLOWED, THRESHOLD)
    if arithmetic == "shift-wide":
        # Both sizes and the effective rate are bounded on this path. Express
        # their products as widened multiplies with explicit checked narrowing.
        for size in ("x.b", "x.d"):
            term = f"(128u64+{size})*rate"
            source = source.replace(term, f"((128u64+{size}).u128*rate.u128).u64")
    with TemporaryDirectory() as tmp:
        path = Path(tmp, "finance.sated")
        path.write_text(source)
        functions = load_project(path)
        with patch("sated.sbpf.balanced_cases", lambda w, c, h: layout(mode, w, c, h)):
            emitted = emit_sbpf(functions, functions["dispatch"], version=2, first_tag=9)
    if arithmetic != "product":
        product = "sated_checked_word_product(v_e, v_f, &ctx->status)"
        assert emitted.count(product) == 1
        # Guarded f is one or two. The validated 32-bit operand fits after
        # shifting in 64 bits. Keep the source guards and their rejection path.
        emitted = emitted.replace(product, "(v_e << (v_f - 1))")
    return emitted


def replay(args, name, out):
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
