"""Compare equivalent source arithmetic on the verified six-sweep dispatcher."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sated.runtime import Machine
from score_rootbit35 import score
from sated.modules import load_project
from sated.sbpf import bounded_arms, emit_sbpf, link_sbpf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("platform", "production", "runners", "edges", "output"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve())
    args = parser.parse_args()
    example = Path("examples/solana/finance.sated")
    original = load_project(example)
    top = (1 << 64) - 1
    for name, patches in [("control", []), ("wrap", ["wrap-add"]),
                          ("wrap-sum", ["wrap-add", "priority-sum"])]:
        build = args.output / name
        build.mkdir(parents=True)
        with TemporaryDirectory() as tmp:
            copied = Path(tmp) / example
            copied.parent.mkdir(parents=True)
            shutil.copyfile(example, copied)
            for change in patches:
                diff = Path("tools/experiments", change + ".patch").resolve()
                subprocess.run(["git", "apply", str(diff)], cwd=tmp, check=True)
            functions = load_project(copied)
            for a in (0, 1, 2, 1 << 63, top - 1, top):
                for b in (0, 1, 2, top - a, min(top, top - a + 1), top):
                    expected = (a + b) % (1 << 64)
                    for program in (original, functions):
                        if Machine(program).invoke(program["wrap_add"], (a, b)) != expected:
                            raise ValueError(f"incorrect wrap for {a}, {b}")

            def dispatch(entry, words):
                word, _, arms = bounded_arms(entry, words)
                return word, 9, arms

            with patch("sated.sbpf.bounded_arms", dispatch):
                source = emit_sbpf(functions, functions["dispatch"], version=2, specialize_selector=True)
        link_sbpf("#define SATED_HIGH_PRODUCT_CHECK 1\n" + source, args.platform, build, version=2)
        elf = build / "program.so"
        print(name, elf.stat().st_size, hashlib.sha256(elf.read_bytes()).hexdigest(), flush=True)
        subprocess.run([args.runners / "sated_accounts", elf, args.edges], check=True)
        for seed, ref in [("350035", args.production), ("3763404382", args.production / "holdout")]:
            out = build / seed
            for impl in ("sated", "rootbit"):
                (out / "bin" / impl).mkdir(parents=True)
            shutil.copyfile(elf, out / "bin/sated/full.so")
            for path in ["full.csv", "bin/rootbit/full.so"]:
                shutil.copyfile(ref / path, out / path)
            for impl in ("sated", "rootbit"):
                with (out / f"{impl}.csv").open("w") as stream:
                    subprocess.run([args.runners / "decisions", "--full", impl], cwd=out,
                                   stdout=stream, check=True)
            if (out / "rootbit.csv").read_bytes() != (ref / "rootbit.csv").read_bytes():
                sys.exit("Rootbit observations differ from production replay")
            score(out)
            print(name, seed, (out / "summary.csv").read_text().splitlines()[-1], flush=True)


if __name__ == "__main__":
    main()
