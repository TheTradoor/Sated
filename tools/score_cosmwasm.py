"""Check paired voucher results and report successful issue/redeem separately."""

import csv
import json
import hashlib
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]


def comparison(result, control):
    delta = [a - b for a, b in zip(result, control, strict=True)]
    return {"wins": sum(d < 0 for d in delta), "ties": delta.count(0), "losses": sum(d > 0 for d in delta)}


def holdout(folder, name, cases):
    data = json.loads((folder / (name + "-holdout.json")).read_text())
    if ([t["case"] for t in data["transactions"]] != cases
            or data["bytes"] != (folder / (name + ".wasm")).stat().st_size):
        raise ValueError("mismatched holdout: " + name)
    return [t["gas"] for t in data["transactions"]]


def score(folder, profiles):
    with (ROOT / "tests/voucher_cases.csv").open() as stream:
        cases = [",".join(row) for row in list(csv.reader(stream))[1:]]
    cohorts = {
        "issue_success": [
            i for i, row in enumerate(cases) if row.startswith("issue,") and row.endswith(",ok")
        ],
        "redeem_success": [
            i for i, row in enumerate(cases) if row.startswith("redeem,") and row.endswith(",ok")
        ],
        "rejected": [i for i, row in enumerate(cases) if row.endswith(",reject")],
        "all": list(range(len(cases))),
    }
    reports = {}
    for profile in profiles:
        rows = {}
        suffix = "" if profile == "size" else "-" + profile
        for port in ("rust", "rust-factored", "sated", "rust-state-first", "sated-deferred"):
            name = port + suffix
            data = json.loads((folder / (name + ".json")).read_text())
            tx = data["transactions"]
            if [r["case"] for r in tx] != cases or data["bytes"] != (
                folder / (name + ".wasm")
            ).stat().st_size:
                raise ValueError("fixture or binary size mismatch: " + name)
            with (folder / (name + ".wasm")).open("rb") as artifact:
                digest = hashlib.file_digest(artifact, "sha256").hexdigest()
            rows[port] = {"bytes": data["bytes"], "sha256": digest, "gas": [r["gas"] for r in tx]}
        summary = {}
        for port, result in rows.items():
            summary[port] = {
                "bytes": result["bytes"],
                "sha256": result["sha256"],
                **{
                    key: statistics.mean(result["gas"][i] for i in indices)
                    for key, indices in cohorts.items()
                },
            }
        for control in ("rust", "rust-factored"):
            differences = [
                a - b for a, b in zip(rows["sated"]["gas"], rows[control]["gas"], strict=True)
            ]
            summary["vs_" + control] = comparison(rows["sated"]["gas"], rows[control]["gas"])
            if profile == "size":
                if control == "rust" and any(
                    summary["sated"][key] >= summary[control][key]
                    for key in ("issue_success", "redeem_success")
                ):
                    raise ValueError(
                        "default build must improve both successful operations against the match implementation"
                    )
                if control == "rust-factored" and (
                    max(differences) > 0 or rows["sated"]["bytes"] > rows[control]["bytes"]
                ):
                    raise ValueError(
                        "default build regressed against the hand-factored Rust control"
                    )
        for control in ("rust", "rust-factored", "rust-state-first"):
            summary["deferred_vs_" + control] = comparison(rows["sated-deferred"]["gas"], rows[control]["gas"])
        if profile == "size":
            historical = json.loads((ROOT / "tests/cosmwasm/baseline-530971f.json").read_text())
            if historical["cases"] != cases:
                raise ValueError("historical trace does not match")
            with (ROOT / "tests/voucher_holdout.csv").open() as stream:
                extra = [",".join(row) for row in list(csv.reader(stream))[1:]]
            additional = holdout(folder, "sated", extra)
            for control in ("rust", "rust-factored"):
                current = summary["vs_" + control]
                old = historical["ports"][control]
                previous = comparison(rows["sated"]["gas"], old["gas"])
                unseen = comparison(additional, holdout(folder, control, extra))
                if current["losses"] or not current["wins"]:
                    raise ValueError("default must improve at least one row with no losses against " + control)
                if previous["wins"] != len(cases) or rows["sated"]["bytes"] >= old["bytes"]:
                    raise ValueError("default must improve all historical rows and size against " + control)
                summary["vs_historical_" + control] = previous
                summary["holdout_vs_" + control] = unseen
            summary["deferred_holdout_vs_state_first"] = comparison(
                holdout(folder, "sated-deferred", extra), holdout(folder, "rust-state-first", extra))
            if (summary["deferred_vs_rust-state-first"]["losses"]
                    or summary["deferred_holdout_vs_state_first"]["losses"]
                    or rows["sated-deferred"]["bytes"] > rows["rust-state-first"]["bytes"]):
                raise ValueError("deferred policy regressed against handwritten state-first Rust")
        reports[profile] = summary
    return reports


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1]), sys.argv[2:]), indent=2))
