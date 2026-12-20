"""Pair every case by opcode and case ID and verify the replay against the published data."""
import gzip
import hashlib
import json
import sys
from pathlib import Path
from statistics import mean


def summary(values):
    ordered = sorted(values)
    return {"mean": round(mean(ordered), 6), "p95": ordered[(95*len(ordered)+99)//100-1],
            "max": ordered[-1]}


def compare(candidate, baseline):
    wins = sum(a < b for a, b in zip(candidate, baseline, strict=True))
    ties = sum(a == b for a, b in zip(candidate, baseline, strict=True))
    return {"cases": len(candidate), "sated": summary(candidate), "rootbit": summary(baseline),
            "wins": wins, "ties": ties, "losses": len(candidate) - wins - ties}


def main():
    baseline, out = map(Path, sys.argv[1:])
    sys.path.insert(0, str(baseline.resolve() / "compare"))
    from score import load

    with gzip.open(baseline / "compare/results.csv.gz", "rt") as stream:
        released = load(stream, reference=True)
    report = {}
    for folder in (out, out / "development"):
        with (folder / "rootbit.csv").open() as stream:
            base_id, base = load(stream)
        with (folder / "c.csv").open() as stream:
            candidate_id, candidate = load(stream)
        if folder == out and (base_id, base) != released:
            raise ValueError("rebuilt Rootbit results differ from the published replay")
        if base_id[0] != "rootbit" or candidate_id[0] != "c":
            raise ValueError("unexpected harness slot")
        ops = {op: compare(candidate[op], base[op]) for op in base}
        if max(candidate["10"]) > 54 or set(base["10"]) != {68}:
            raise ValueError("vault must stay at or below 54 CU for Sated and at exactly 68 CU for pinned Rootbit")
        if sum(candidate["5"]) >= sum(base["5"]):
            raise ValueError("add_liquidity must beat the matched Rootbit mean on both corpora")
        # The pinned generator alternates application draws (even case IDs)
        # and full-width draws (odd IDs). load() returns values in case-ID order.
        wide = compare(candidate["5"][1::2], base["5"][1::2])
        if wide["cases"] != 5000 or wide["sated"]["p95"] > 464:
            raise ValueError("expected 5,000 full-width add_liquidity cases with P95 at or below 464 CU")
        if any(row["wins"] != row["cases"] for row in ops.values()):
            raise ValueError("expected strict CU wins on every matched decision in the two pinned corpora")
        ops["5"]["full_width"] = wide
        if sum(candidate["8"]) >= sum(base["8"]):
            raise ValueError("fee schedule must beat the matched Rootbit mean on each corpus")
        overall = compare(sum(candidate.values(), []), sum(base.values(), []))
        if overall["sated"]["mean"] >= overall["rootbit"]["mean"]:
            raise ValueError("Sated must beat the matched Rootbit mean over all 14 operations")
        report["release" if folder == out else "development"] = {
            "inputs_sha256": hashlib.sha256((folder / "full.csv").read_bytes()).hexdigest(),
            "all": overall, "operations": ops,
        }
    for name, slot in [("sated", "c"), ("rootbit", "rootbit")]:
        elf = (out / "bin" / slot / "full.so").read_bytes()
        report[name] = {"elf_bytes": len(elf), "elf_sha256": hashlib.sha256(elf).hexdigest()}
    if report["sated"]["elf_bytes"] >= report["rootbit"]["elf_bytes"]:
        raise ValueError("the finance release ELF must be smaller than the pinned Rootbit ELF")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
