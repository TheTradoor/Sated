"""Replay the previous failing seed and the current ELF-derived seed in LiteSVM."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys

PREVIOUS_ELF = "01eb470f38230af9b4701f01e2c02ca4bfa0a750d17a53258e7faabe2f01f269"
SEED_EXPRESSION = "(240000 if holdout else 230000 if sys.argv[2:] else 250000)"


def measure(folder, harness, port):
    path = folder / (port + ".csv")
    with path.open("w") as stream:
        subprocess.run([harness, "--full", port], stdout=stream, cwd=folder, check=True)
    values = {}
    with path.open() as stream:
        for row in csv.DictReader(stream):
            key = int(row["operation"]), int(row["case"])
            if row["impl"] != port or key in values:
                raise ValueError(f"duplicate or unexpected row in {path}")
            values[key] = int(row["cu"])
    if set(values) != {(op, case) for op in range(1, 15) for case in range(10_000)}:
        raise ValueError(f"missing or invalid case IDs in {path}")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("rootbit", "oracle", "bins", "output"):
        parser.add_argument(name, type=lambda arg: Path(arg).resolve())
    args = parser.parse_args()
    frozen = hashlib.sha256((args.bins / "c/full.so").read_bytes()).hexdigest()
    generator = (args.rootbit / "compare/full.py").read_text()
    if generator.count(SEED_EXPRESSION) != 1:
        raise ValueError("unrecognized upstream seed expression")
    harness = (
        Path(os.environ.get("CARGO_TARGET_DIR", args.bins.parent / "target")).resolve()
        / "release/decisions"
    )
    for name, seed_sha in (("previous", PREVIOUS_ELF), ("frozen", frozen)):
        folder = args.output / name
        folder.mkdir(parents=True, exist_ok=True)
        link = folder / "bin"
        if not link.exists():
            link.symlink_to(args.bins, target_is_directory=True)
        if link.resolve() != args.bins:
            raise ValueError(f"unexpected binary directory in {folder}")
        seed = int(seed_sha[:16], 16)
        script = folder / "generate.py.snapshot"
        script.write_text(generator.replace(SEED_EXPRESSION, str(seed)))
        inputs = folder / "full.csv"
        with inputs.open("w") as stream:
            subprocess.run([sys.executable, script, args.oracle], stdout=stream, check=True)
        candidate = measure(folder, harness, "c")
        control = measure(folder, harness, "rootbit")
        diff = [value - control[k] for k, value in candidate.items()]
        result = {
            "elf_sha256": frozen,
            "seed": seed,
            "cases": len(diff),
            "inputs_sha256": hashlib.sha256(inputs.read_bytes()).hexdigest(),
            "sated_mean": statistics.mean(candidate.values()),
            "rootbit_mean": statistics.mean(control.values()),
            "strict_wins": sum(v < 0 for v in diff),
            "ties": diff.count(0),
            "losses": sum(v > 0 for v in diff),
            "max_delta": max(diff),
        }
        if name == "previous":
            result["remove_liquidity_5598"] = [candidate[6, 5598], control[6, 5598]]
        (folder / "report.json").write_text(json.dumps(result, indent=2) + "\n")
        if max(diff) >= 0 or (
            name == "previous" and (control[6, 5598] != 172 or candidate[6, 5598] > 171)
        ):
            raise RuntimeError(f"{name} comparison failed: {result}")
        print(name, json.dumps(result))


if __name__ == "__main__":
    main()
