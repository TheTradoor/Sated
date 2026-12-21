"""Measure the three stock APIs on a dedicated PostgreSQL database and audit every write."""

import argparse
import csv
import hashlib
import http.client
import itertools
import json
import math
import os
import platform
import random
import statistics
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

VARIANTS = ("sated", "rust", "sql")
PERMUTATIONS = tuple(itertools.permutations(VARIANTS))
RAW_FIELDS = (
    "round",
    "workload",
    "variant",
    "phase",
    "index",
    "worker",
    "request_id",
    "sku",
    "quantity",
    "http_status",
    "remaining",
    "start_offset_ns",
    "latency_ns",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def psql(database, statement):
    env = os.environ.copy()
    if database:
        env["PGDATABASE"] = database
    proc = subprocess.run(
        ["psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1"],
        input=statement,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    return proc.stdout.strip()


@dataclass(frozen=True)
class Request:
    index: int
    worker: int
    request_id: str
    sku: int
    body: bytes


def workload_requests(sku_base, sku_count, count, concurrency, seed):
    offsets = [i % sku_count for i in range(count)]
    random.Random(seed).shuffle(offsets)
    requests = []
    for index, offset in enumerate(offsets):
        sku = sku_base + offset
        identifier = str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"sated:stock:bench:v1:{sku_base}:{index}")
        )
        payload = {"request_id": identifier, "sku": sku, "quantity": 1}
        data = json.dumps(payload, separators=(",", ":")).encode("ascii")
        requests.append(Request(index, index % concurrency, identifier, sku, data))
    return requests


def submit(conn, path, requests, phase):
    records = []
    for r in requests:
        start = time.perf_counter_ns()
        conn.request(
            "POST", path, body=r.body, headers={"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        body = response.read()
        end = time.perf_counter_ns()
        require(
            not response.will_close and conn.sock is not None,
            "Server closed a persistent connection during the benchmark",
        )
        require(
            response.status == 201,
            f"{r.request_id}: expected HTTP 201, got {response.status}: {body[:200]!r}",
        )
        result = json.loads(body)
        require(
            result.get("request_id") == r.request_id
            and result.get("sku") == r.sku
            and result.get("quantity") == 1
            and result.get("status") == "reserved"
            and type(result.get("remaining")) is int,
            f"Unexpected reservation response for {r.request_id}: {result!r}",
        )
        records.append((phase, r, response.status, result["remaining"], start, end))
    return records


def trial(url, sku_base, item_count, profile, database, seed):
    """Warm on dedicated inventory; start all persistent connections at a barrier."""
    concurrency = profile["clients"]
    warm = workload_requests(
        sku_base, item_count, profile["warmup_per_round"], concurrency, seed
    )
    live = workload_requests(
        sku_base + item_count,
        item_count,
        profile["requests_per_round"],
        concurrency,
        seed + 1,
    )
    skus = list(range(sku_base, sku_base + 2 * item_count))
    stock = profile["initial_stock"]
    # Refuse to reset existing rows. Each trial owns its SKU range even after a failure.
    psql(
        database,
        f"INSERT INTO inventory(sku,available) SELECT i,{stock} "
        f"FROM generate_series({skus[0]},{skus[-1]}) AS i;",
    )
    address = urlsplit(url)
    require(
        address.scheme in ("http", "https")
        and address.hostname
        and not address.query
        and not address.fragment,
        "Supply an HTTP(S) API base URL",
    )
    connection = (
        http.client.HTTPSConnection
        if address.scheme == "https"
        else http.client.HTTPConnection
    )
    endpoint = address.path.rstrip("/") + "/reservations"
    start = []
    barrier = threading.Barrier(
        concurrency, action=lambda: start.append(time.perf_counter_ns()), timeout=60
    )

    def worker(worker_id):
        conn = connection(address.hostname, address.port, timeout=30)
        try:
            observations = submit(
                conn, endpoint, warm[worker_id::concurrency], "warmup"
            )
            barrier.wait()
            observations.extend(
                submit(conn, endpoint, live[worker_id::concurrency], "measured")
            )
            return observations
        except BaseException:
            barrier.abort()
            raise
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(worker, i) for i in range(concurrency)]
        records = [record for future in futures for record in future.result()]
    observed = {
        r.request_id: (r.sku, 1, "reserved", remaining)
        for _, r, _, remaining, _, _ in records
    }
    require(len(observed) == len(warm) + len(live), "Repeated request ID in fixture")
    query = f"""
    SELECT json_build_object('inventory', (SELECT json_agg(json_build_array(sku,available))
      FROM inventory WHERE sku BETWEEN {skus[0]} AND {skus[-1]}),
      'reservations', (SELECT json_agg(json_build_array(request_id,sku,quantity,outcome,remaining))
      FROM reservations WHERE sku BETWEEN {skus[0]} AND {skus[-1]}));
    """
    state = json.loads(psql(database, query))
    debits = Counter(r.sku for r in warm + live)
    inventory = dict(state["inventory"])
    expected_stock = {sku: stock - debits[sku] for sku in skus}
    require(inventory == expected_stock, "Unexpected final inventory")
    journal = {key: tuple(values) for key, *values in state["reservations"]}
    require(
        journal == observed and len(journal) == len(state["reservations"]),
        "PostgreSQL reservation rows differ from HTTP responses",
    )
    remaining_by_sku = defaultdict(list)
    for sku, _, _, remaining in journal.values():
        remaining_by_sku[sku].append(remaining)
    for sku in skus:
        require(
            sorted(remaining_by_sku[sku]) == list(range(expected_stock[sku], stock)),
            f"Nonconsecutive committed stock for SKU {sku}",
        )
    measured = [record for record in records if record[0] == "measured"]
    elapsed_ns = max(record[-1] for record in measured) - start[0]
    latencies = sorted(end - began for *_, began, end in measured)
    metrics = {
        "count": len(live),
        "elapsed_ns": elapsed_ns,
        "requests_per_second": len(live) * 1e9 / elapsed_ns,
        "p95_ms": latencies[math.ceil(len(live) * 0.95) - 1] / 1e6,
        "p99_ms": latencies[math.ceil(len(live) * 0.99) - 1] / 1e6,
        "warmup_count": len(warm),
        "warmup_first_sku": sku_base,
        "measured_first_sku": sku_base + item_count,
        "sku_count": item_count,
        "final_measured_stock_sum": sum(inventory[sku] for sku in skus[item_count:]),
        "verified_reservation_rows": len(journal),
    }
    raw = [
        (
            phase,
            r.index,
            r.worker,
            r.request_id,
            r.sku,
            1,
            status,
            remaining,
            began - start[0],
            end - began,
        )
        for phase, r, status, remaining, began, end in records
    ]
    return metrics, raw


def validate(profile, first):
    for k in (
        "clients",
        "rounds",
        "requests_per_round",
        "warmup_per_round",
        "initial_stock",
        "spread_skus",
    ):
        require(
            type(profile.get(k)) is int and profile[k] > 0,
            "Invalid profile field: " + k,
        )
    require(
        type(profile.get("seed")) is int and profile.get("quantity") == 1,
        "Invalid seed or quantity",
    )
    require(
        profile.get("variants") == list(VARIANTS)
        and profile.get("workloads") == ["hot", "spread"],
        "Expected sated, rust and sql on hot and spread workloads",
    )
    require(
        profile["rounds"] >= 6 and profile["rounds"] % 6 == 0,
        "Use complete six-order rotations",
    )
    require(profile["clients"] == 8, "Use eight clients")
    require(
        min(profile["requests_per_round"], profile["warmup_per_round"])
        >= profile["clients"],
        "Every connection must warm up",
    )
    require(
        profile["initial_stock"]
        >= max(profile["requests_per_round"], profile["warmup_per_round"]),
        "Throughput fixture requires sufficient stock",
    )
    required_skus = profile["rounds"] * len(VARIANTS) * 2 * (1 + profile["spread_skus"])
    require(
        first > 0 and first + required_skus - 1 <= 2147483647, "SKU range out of bounds"
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--profile", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True, help="new output directory")
    cli.add_argument(
        "--database",
        help="PostgreSQL test database name; defaults to libpq environment",
    )
    cli.add_argument("--sku-start", type=int, default=1000000)
    for name in VARIANTS:
        cli.add_argument(
            "--" + name, required=True, help=f"base URL for the {name} API"
        )
    args = cli.parse_args()
    profile_raw = args.profile.read_bytes()
    profile = json.loads(profile_raw)
    if "benchmark" in profile:
        profile = profile["benchmark"]
    cursor = args.sku_start
    validate(profile, cursor)
    state = json.loads(
        psql(
            args.database,
            "SELECT json_build_object('version',version(),'fsync',current_setting('fsync'),"
            "'synchronous_commit',current_setting('synchronous_commit'),"
            "'full_page_writes',current_setting('full_page_writes'));",
        )
    )
    require(
        all(
            state[key] == "on"
            for key in ("fsync", "full_page_writes", "synchronous_commit")
        ),
        "Default PostgreSQL durability settings must be on",
    )
    args.output.mkdir(parents=True, exist_ok=False)
    rounds = []
    with (args.output / "latencies.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(RAW_FIELDS)
        for i in range(profile["rounds"]):
            workloads = [("hot", 1), ("spread", profile["spread_skus"])]
            if i % 2:
                workloads.reverse()
            for workload, width in workloads:
                order = PERMUTATIONS[i % 6]
                for position, variant in enumerate(order):
                    prefix = (i + 1, workload, variant)
                    result, raw = trial(
                        getattr(args, variant),
                        cursor,
                        width,
                        profile,
                        args.database,
                        profile["seed"] + 4 * i + (2 if workload == "spread" else 0),
                    )
                    cursor += 2 * width
                    writer.writerows((*prefix, *row) for row in raw)
                    f.flush()
                    rounds.append(
                        dict(
                            zip(("round", "workload", "variant"), prefix),
                            position=position + 1,
                            **result,
                        )
                    )
                    print(
                        f"{i+1}/{profile['rounds']} {workload} {variant}: {result['requests_per_second']:.1f} req/s",
                        flush=True,
                    )
    summary = []
    for workload in ("hot", "spread"):
        for name in VARIANTS:
            group = [
                r for r in rounds if r["workload"] == workload and r["variant"] == name
            ]
            summary.append(
                {
                    "workload": workload,
                    "variant": name,
                    "rounds": len(group),
                    **{
                        k: statistics.median(r[k] for r in group)
                        for k in ("requests_per_second", "p95_ms", "p99_ms")
                    },
                }
            )
    result = {
        "profile": profile,
        "profile_sha256": hashlib.sha256(profile_raw).hexdigest(),
        "postgres": state,
        "python": sys.version,
        "platform": platform.platform(),
        "raw_csv_sha256": hashlib.sha256(
            (args.output / "latencies.csv").read_bytes()
        ).hexdigest(),
        "metrics": "Throughput from warmed barrier to final response body; nearest-rank round P95/P99 over HTTP request to full body. Summaries are medians of independent trial values.",
        "summary": summary,
        "rounds": rounds,
    }
    (args.output / "results.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
