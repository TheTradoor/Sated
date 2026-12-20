"""Compare the frozen approval cases with the receipts archived at merge of PR #20."""
import json
from pathlib import Path

BASELINE = Path(__file__).resolve().parents[1] / "tests/funded/baseline-pr20.json"


def historical(runtime, cohorts, *, size, opens, publish=None):
    snapshot = json.loads(BASELINE.read_text())
    old = snapshot[runtime]
    comparison = {"commit": snapshot["commit"], "run": snapshot["run"], "baseline_bytes": old["bytes"]}
    for cohort, rows in cohorts.items():
        previous = old[cohort]
        if [case for case, gas in rows] != list(previous):
            raise ValueError(f"{runtime} {cohort} no longer matches the baseline cases")
        deltas = [gas - previous[case] for case, gas in rows]
        comparison[cohort] = {"wins": sum(v < 0 for v in deltas), "ties": deltas.count(0),
                              "losses": sum(v > 0 for v in deltas), "gas_delta": sum(deltas),
                              "current_gas": sum(gas for case, gas in rows), "baseline_gas": sum(previous.values())}
    if set(opens) != set(old["open"]):
        raise ValueError("opening receipts do not match the frozen sequences")
    comparison["bytes_delta"] = size - old["bytes"]
    comparison["open_gas_delta"] = {group: gas - old["open"][group] for group, gas in opens.items()}
    current = sum(opens.values()) + sum(comparison[c]["current_gas"] for c in cohorts)
    baseline = sum(old["open"].values()) + sum(comparison[c]["baseline_gas"] for c in cohorts)
    if publish is not None:
        current += publish
        baseline += old["publish"]
        comparison["publish_gas_delta"] = publish - old["publish"]
    comparison["four_escrows"] = {"current_gas": current, "baseline_gas": baseline,
                                  "gas_delta": current - baseline, "includes_one_publish": publish is not None}
    return comparison
