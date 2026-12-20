"""Check paired voucher results and report successful issue/redeem separately."""

import csv
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]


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
        for port in ("rust", "rust-factored", "sated"):
            name = port + suffix
            data = json.loads((folder / (name + ".json")).read_text())
            tx = data["transactions"]
            if [r["case"] for r in tx] != cases or data["bytes"] != (
                folder / (name + ".wasm")
            ).stat().st_size:
                raise ValueError("fixture or binary size mismatch: " + name)
            rows[port] = {"bytes": data["bytes"], "gas": [r["gas"] for r in tx]}
        summary = {}
        for port, result in rows.items():
            summary[port] = {
                "bytes": result["bytes"],
                **{
                    key: statistics.mean(result["gas"][i] for i in indices)
                    for key, indices in cohorts.items()
                },
            }
        for control in ("rust", "rust-factored"):
            differences = [
                a - b for a, b in zip(rows["sated"]["gas"], rows[control]["gas"], strict=True)
            ]
            summary["vs_" + control] = {
                "wins": sum(d < 0 for d in differences),
                "ties": differences.count(0),
                "losses": sum(d > 0 for d in differences),
            }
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
        reports[profile] = summary
    return reports


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1]), sys.argv[2:]), indent=2))
