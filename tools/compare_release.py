"""Compare a completed Sated replay with the pinned upstream full-suite observations."""
import argparse
import csv
import gzip
import hashlib
from pathlib import Path

NAMES = {
    "rootbit": "Rootbit", "rust": "Optimized Rust", "c": "Optimized C",
    "pinocchio": "Pinocchio", "anchor": "Anchor", "lean": "Lean-SVM",
    "rattle": "Rattle", "typesol": "TypeSOL", "assembly": "Handwritten sBPF",
    "quasar": "Quasar",
}
INPUT_SHA = "8beb6f126bbaf3a515ae319af1f960999f9432c462590899eccfab8c0921f176"
ARCHIVE_SHA = "8599ddfe53af5665d178c3791276c8caab3513bd48dfd1a0b269fcc8e8a987ee"
HEADER = ["impl", "group", "operation", "case", "cu", "bytes"]
OPS = 14
COUNT = 10000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(stream, names, archive=False):
    rows = csv.reader(stream)
    require(next(rows, None) == HEADER, "unexpected CSV header")
    costs = {name: [0] * (OPS * COUNT) for name in names}
    sizes = {}
    for name, group, op, case, cu, size in rows:
        if archive and group != "full":
            continue
        require(group == "full" and name in costs, "unexpected implementation or workload")
        op, case, cu, size = map(int, (op, case, cu, size))
        require(1 <= op <= OPS and 0 <= case < COUNT, "invalid operation or case")
        index = (op - 1) * COUNT + case
        require(cu > 0 and costs[name][index] == 0, "invalid cost or duplicate")
        require(size > 0 and sizes.setdefault(name, size) == size, "inconsistent ELF size")
        costs[name][index] = cu
    require(all(all(values) for values in costs.values()), "missing case")
    return costs, sizes


def metrics(name, values, size, ours, op):
    ordered = sorted(values)
    pairs = list(zip(ours, values, strict=True))
    wins = sum(a < b for a, b in pairs)
    ties = sum(a == b for a, b in pairs)
    return [op, name, len(values), f"{sum(values)/len(values):.6f}",
            ordered[(95 * len(values) + 99) // 100 - 1], ordered[-1], size,
            wins, ties, len(values) - wins - ties]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("rootbit", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    require(hashlib.sha256((opts.replay / "full.csv").read_bytes()).hexdigest() == INPUT_SHA,
            "release input digest mismatch")
    archive = opts.rootbit / "compare/results.csv.gz"
    require(hashlib.sha256(archive.read_bytes()).hexdigest() == ARCHIVE_SHA,
            "upstream release observations differ from pinned archive")
    with gzip.open(archive, "rt") as stream:
        ports, sizes = load(stream, NAMES, archive=True)
    manifest = dict(line.split()[::-1] for line in
                    (opts.rootbit / "compare/inputs.sha256").read_text().splitlines() if line.strip())
    rebuilt = {"rootbit", "rust", "pinocchio", "anchor"}
    provenance = {}
    for name, title in NAMES.items():
        filename = "kernels.so" if name == "rattle" else "full.so"
        digest = manifest[f"bin/{name}/{filename}"]
        if name in rebuilt:
            binary = opts.replay / "bin" / name / filename
            require(hashlib.sha256(binary.read_bytes()).hexdigest() == digest, f"{name} ELF digest mismatch")
        provenance[title] = ("rebuilt" if name in rebuilt else "upstream archive", digest)
    provenance["Sated"] = ("rebuilt", hashlib.sha256((opts.replay / "bin/c/full.so").read_bytes()).hexdigest())
    for name in ("rust", "pinocchio", "anchor"):
        with (opts.replay / f"{name}.csv").open() as stream:
            observed, observed_sizes = load(stream, [name])
        require(observed[name] == ports[name] and observed_sizes[name] == sizes[name],
                f"rebuilt {name} differs from published measurements")
    with (opts.replay / "rootbit.csv").open() as stream:
        control, control_size = load(stream, ["rootbit"])
    require(control["rootbit"] == ports["rootbit"] and control_size["rootbit"] == sizes["rootbit"],
            "local control differs from published Rootbit")
    with (opts.replay / "c.csv").open() as stream:
        candidate, candidate_size = load(stream, ["c"])
    ours = candidate["c"]
    require((opts.replay / "bin/c/full.so").stat().st_size == candidate_size["c"],
            "Sated ELF size mismatch")
    entries = [("Sated", ours, candidate_size["c"])]
    entries.extend((NAMES[name], ports[name], sizes[name]) for name in NAMES)
    with opts.output.open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["operation", "implementation", "cases", "mean_cu", "p95_cu", "max_cu",
                         "elf_bytes", "sated_lower", "equal", "sated_higher", "source", "elf_sha256"])
        for op in range(OPS + 1):
            sample = slice(None) if op == 0 else slice((op-1)*COUNT, op*COUNT)
            for name, values, size in entries:
                writer.writerow([*metrics(name, values[sample], size, ours[sample], op or "all"), *provenance[name]])


if __name__ == "__main__":
    main()
