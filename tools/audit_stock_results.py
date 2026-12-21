"""Independently reconcile full stock receipt CSV with the published round and median tables."""

import csv
import hashlib
import itertools
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

base = Path(sys.argv[1])
blob = (base / "latencies.csv").read_bytes()
report = json.loads((base / "results.json").read_text())
assert hashlib.sha256(blob).hexdigest() == report["raw_csv_sha256"]
profile = report["profile"]
variants, workloads = profile["variants"], profile["workloads"]
with (base / "latencies.csv").open() as f:
    rows = list(csv.DictReader(f))
groups = defaultdict(list)
ids = {row["request_id"] for row in rows}
assert (
    len(rows)
    == len(ids)
    == len(variants)
    * len(workloads)
    * profile["rounds"]
    * (profile["requests_per_round"] + profile["warmup_per_round"])
)
for row in rows:
    groups[(int(row["round"]), row["workload"], row["variant"])].append(row)
assert len(report["rounds"]) == len(groups)
for summary in report["rounds"]:
    group = groups.pop((summary["round"], summary["workload"], summary["variant"]))
    warmup = [r for r in group if r["phase"] == "warmup"]
    measured = [r for r in group if r["phase"] == "measured"]
    stock = profile["initial_stock"]
    expected_width = 1 if summary["workload"] == "hot" else profile["spread_skus"]
    assert summary["sku_count"] == expected_width
    for samples, expected_count, first_sku in [
        (measured, profile["requests_per_round"], summary["measured_first_sku"]),
        (warmup, profile["warmup_per_round"], summary["warmup_first_sku"]),
    ]:
        assert len(samples) == expected_count
        assert {int(r["index"]) for r in samples} == set(range(expected_count))
        assert {int(r["worker"]) for r in samples} == set(range(profile["clients"]))
        assert {int(r["http_status"]) for r in samples} == {201}
        assert {int(r["quantity"]) for r in samples} == {1}
        skus = Counter(int(r["sku"]) for r in samples)
        assert max(skus.values()) - min(skus.values()) <= 1
        assert all(first_sku <= i < first_sku + expected_width for i in skus)
        balances = defaultdict(list)
        for r in samples:
            balances[int(r["sku"])].append(int(r["remaining"]))
        for sku, values in balances.items():
            assert sorted(values) == list(range(stock - skus[sku], stock))
    assert all(int(r["start_offset_ns"]) >= 0 for r in measured)
    assert all(int(r["start_offset_ns"]) + int(r["latency_ns"]) <= 0 for r in warmup)
    latencies = sorted(int(r["latency_ns"]) for r in measured)
    elapsed = max(int(r["start_offset_ns"]) + int(r["latency_ns"]) for r in measured)
    n = len(measured)
    assert summary["count"] == n and summary["elapsed_ns"] == elapsed
    assert math.isclose(summary["requests_per_second"], n / (elapsed / 1e9))
    assert summary["p95_ms"] == latencies[(95 * n + 99) // 100 - 1] / 1e6
    assert summary["p99_ms"] == latencies[(99 * n + 99) // 100 - 1] / 1e6
    assert summary["verified_reservation_rows"] == len(group)
    assert summary["final_measured_stock_sum"] == expected_width * stock - n
assert not groups
for workload in workloads:
    numbered = defaultdict(dict)
    for r in report["rounds"]:
        if r["workload"] == workload:
            numbered[r["round"]][r["position"]] = r["variant"]
    assert set(numbered) == set(range(1, profile["rounds"] + 1))
    orders = [tuple(position[i] for i in (1, 2, 3)) for position in numbered.values()]
    for permutation in itertools.permutations(variants):
        assert orders.count(permutation) == profile["rounds"] // 6
assert len(report["summary"]) == len(workloads) * len(variants)
for total in report["summary"]:
    matching = [
        r
        for r in report["rounds"]
        if (r["variant"], r["workload"]) == (total["variant"], total["workload"])
    ]
    for key in ["requests_per_second", "p95_ms", "p99_ms"]:
        assert total[key] == statistics.median(r[key] for r in matching)
print(
    f"{len(rows):,} raw receipts, all balances, {len(report['rounds'])} rounds and "
    f"{len(report['summary'])} median rows reconciled"
)
