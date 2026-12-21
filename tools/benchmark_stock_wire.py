"""Direct PostgreSQL stored-function benchmark. This collector does not use the HTTP services."""

import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import platform
import statistics
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmark_stock import require, validate, workload_requests

QUERY = "SELECT result,balance FROM reserve_stock(%s,%s,%s)"
VARIANT = "sql-wire"
FIELDS = (
    "round",
    "workload",
    "variant",
    "phase",
    "index",
    "worker",
    "request_id",
    "sku",
    "quantity",
    "db_outcome",
    "remaining",
    "start_offset_ns",
    "latency_ns",
)
METRICS = ("requests_per_second", "p95_ms", "p99_ms")


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_cases(base, width, n, workers, seed):
    return [
        (r, (uuid.UUID(r.request_id), r.sku, 1))
        for r in workload_requests(base, width, n, workers, seed)
    ]


def submit_batch(cursor, cases, phase):
    observations = []
    for r, params in cases:
        start = time.perf_counter_ns()
        cursor.execute(QUERY, params, prepare=True)
        result = cursor.fetchall()
        end = time.perf_counter_ns()
        require(
            len(result) == 1
            and result[0][0] == "reserved"
            and type(result[0][1]) is int,
            f"Reservation {r.request_id} returned {result!r}",
        )
        observations.append((phase, r, result[0][1], start, end))
    return observations


def check_state(admin, first, width, stock, records):
    final = dict(
        admin.execute(
            "SELECT sku,available FROM inventory WHERE sku BETWEEN %s AND %s",
            (first, first + 2 * width - 1),
        ).fetchall()
    )
    debits = Counter(r.sku for _, r, _, _, _ in records)
    require(
        final == {sku: stock - debits[sku] for sku in range(first, first + 2 * width)},
        "Incorrect final inventory",
    )
    stored = admin.execute(
        "SELECT request_id,sku,quantity,outcome,remaining FROM reservations "
        "WHERE sku BETWEEN %s AND %s",
        (first, first + 2 * width - 1),
    ).fetchall()
    journal = {str(key): tuple(row) for key, *row in stored}
    received = {
        r.request_id: (r.sku, 1, "reserved", remaining)
        for _, r, remaining, _, _ in records
    }
    require(
        len(records) == len(received) == len(stored) and journal == received,
        "The database ledger differs from client responses",
    )
    balances = defaultdict(list)
    for sku, _, _, remaining in journal.values():
        balances[sku].append(remaining)
    for sku, available in final.items():
        require(
            sorted(balances[sku]) == list(range(available, stock)),
            f"Nonconsecutive remaining quantities for SKU {sku}",
        )
    return sum(final[sku] for sku in range(first + width, first + 2 * width))


def trial(connect, admin, first, width, profile, seed):
    workers = profile["clients"]
    warm_count, count = profile["warmup_per_round"], profile["requests_per_round"]
    warm = prepare_cases(first, width, warm_count, workers, seed)
    live = prepare_cases(first + width, width, count, workers, seed + 1)
    stock = profile["initial_stock"]
    admin.execute(
        "INSERT INTO inventory(sku,available) SELECT i,%s FROM generate_series(%s::int,%s::int) AS i",
        (stock, first, first + 2 * width - 1),
    )
    started = []
    barrier = threading.Barrier(
        workers, action=lambda: started.append(time.perf_counter_ns()), timeout=60
    )

    def worker(i):
        try:
            with connect() as conn, conn.cursor() as cur:
                cur.execute("SHOW synchronous_commit")
                require(
                    cur.fetchone()[0] == "on", "Worker is missing synchronous commit"
                )
                cur.execute("SHOW transaction_isolation")
                require(
                    cur.fetchone()[0] == "read committed", "Expected READ COMMITTED"
                )
                observations = submit_batch(cur, warm[i::workers], "warmup")
                barrier.wait()
                observations.extend(submit_batch(cur, live[i::workers], "measured"))
                return observations
        except BaseException:
            barrier.abort()
            raise

    with ThreadPoolExecutor(max_workers=workers) as pool:
        by_worker = pool.map(worker, range(workers))
        records = [r for per_worker in by_worker for r in per_worker]
    final_sum = check_state(admin, first, width, stock, records)
    measured = [r for r in records if r[0] == "measured"]
    elapsed = max(r[-1] for r in measured) - started[0]
    samples = sorted(end - began for _, _, _, began, end in measured)
    result = {
        "count": count,
        "elapsed_ns": elapsed,
        "requests_per_second": count * 1e9 / elapsed,
        "p95_ms": samples[math.ceil(count * 0.95) - 1] / 1e6,
        "p99_ms": samples[math.ceil(count * 0.99) - 1] / 1e6,
        "warmup_count": warm_count,
        "warmup_first_sku": first,
        "measured_first_sku": first + width,
        "sku_count": width,
        "final_measured_stock_sum": final_sum,
        "verified_reservation_rows": len(records),
    }
    raw = [
        (
            phase,
            r.index,
            r.worker,
            r.request_id,
            r.sku,
            1,
            "reserved",
            remaining,
            began - started[0],
            end - began,
        )
        for phase, r, remaining, began, end in records
    ]
    return result, raw


def audit(folder):
    """Independently recompute every reported timing and returned stock from raw CSV."""
    report = json.loads((folder / "results.json").read_text())
    raw = folder / "latencies.csv"
    require(report["raw_csv_sha256"] == file_hash(raw), "Raw CSV digest mismatch")
    profile = report["profile"]
    with raw.open(newline="") as f:
        rows = list(csv.DictReader(f))
    ids = {r["request_id"] for r in rows}
    expected_count = (
        profile["rounds"]
        * 2
        * (profile["requests_per_round"] + profile["warmup_per_round"])
    )
    require(
        len(ids) == len(rows) == expected_count,
        "Wrong receipt count or duplicate request IDs",
    )
    groups = defaultdict(list)
    for r in rows:
        require(
            r["variant"] == VARIANT and r["db_outcome"] == "reserved",
            "Unexpected variant or outcome",
        )
        groups[(int(r["round"]), r["workload"])].append(r)
    expected_keys = {
        (i, w) for i in range(1, profile["rounds"] + 1) for w in profile["workloads"]
    }
    require(set(groups) == expected_keys, "Missing raw trials")
    medians = defaultdict(lambda: defaultdict(list))
    for summary in report["rounds"]:
        key = (summary["round"], summary["workload"])
        records = groups.pop(key)
        width = 1 if key[1] == "hot" else profile["spread_skus"]
        require(summary["sku_count"] == width, "Wrong workload width")
        seed = profile["seed"] + 4 * (key[0] - 1) + (2 if key[1] == "spread" else 0)
        for phase, base, n, phase_seed in (
            (
                "measured",
                summary["measured_first_sku"],
                profile["requests_per_round"],
                seed + 1,
            ),
            ("warmup", summary["warmup_first_sku"], profile["warmup_per_round"], seed),
        ):
            part = sorted(
                (r for r in records if r["phase"] == phase),
                key=lambda r: int(r["index"]),
            )
            require(len(part) == n, f"Missing {phase} rows")
            corpus = workload_requests(base, width, n, profile["clients"], phase_seed)
            balances = defaultdict(list)
            for r, expected in zip(part, corpus):
                require(
                    (
                        int(r["index"]),
                        int(r["worker"]),
                        r["request_id"],
                        int(r["sku"]),
                        int(r["quantity"]),
                    )
                    == (
                        expected.index,
                        expected.worker,
                        expected.request_id,
                        expected.sku,
                        1,
                    ),
                    "Wrong paired corpus",
                )
                offset, latency = int(r["start_offset_ns"]), int(r["latency_ns"])
                require(
                    latency > 0
                    and (offset >= 0 if phase == "measured" else offset + latency <= 0),
                    "Incorrect timing or warmup overlap",
                )
                balances[expected.sku].append(int(r["remaining"]))
            for values in balances.values():
                require(
                    sorted(values)
                    == list(
                        range(
                            profile["initial_stock"] - len(values),
                            profile["initial_stock"],
                        )
                    ),
                    "Inconsistent returned balance",
                )
        measured = [r for r in records if r["phase"] == "measured"]
        latencies = sorted(int(r["latency_ns"]) for r in measured)
        elapsed = max(
            int(r["start_offset_ns"]) + int(r["latency_ns"]) for r in measured
        )
        n = len(measured)
        recalculated = {
            "requests_per_second": n / (elapsed / 1e9),
            "p95_ms": latencies[(95 * n + 99) // 100 - 1] / 1e6,
            "p99_ms": latencies[(99 * n + 99) // 100 - 1] / 1e6,
        }
        require(
            summary["count"] == n
            and summary["elapsed_ns"] == elapsed
            and summary["verified_reservation_rows"] == len(records)
            and summary["final_measured_stock_sum"]
            == width * profile["initial_stock"] - n,
            "Counter mismatch",
        )
        for k, value in recalculated.items():
            require(
                math.isclose(summary[k], value, rel_tol=1e-12),
                "Round metric mismatch: " + k,
            )
            medians[key[1]][k].append(value)
    require(
        not groups and len(report["summary"]) == len(profile["workloads"]),
        "Incomplete summary",
    )
    for row in report["summary"]:
        series = medians.pop(row["workload"])
        require(
            row["variant"] == VARIANT and row["rounds"] == profile["rounds"],
            "Unexpected summary row",
        )
        for k in METRICS:
            require(
                math.isclose(row[k], statistics.median(series[k]), rel_tol=1e-12),
                "Median mismatch: " + k,
            )
    require(not medians, "Missing workload")
    print(f"{len(rows):,} direct PostgreSQL receipts verified", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path)
    parser.add_argument(
        "--wire-profile", type=Path, help="separate frozen SQL-wire manifest"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--audit", type=Path, help="offline audit of an existing output directory"
    )
    parser.add_argument("--sku-start", type=int, default=2000000)
    parser.add_argument(
        "--database", default="", help="libpq conninfo; defaults to the PG environment"
    )
    args = parser.parse_args()
    if args.audit:
        audit(args.audit)
        return
    if not args.profile or not args.output:
        parser.error("--profile and --output are required when recording")
    import psycopg
    from psycopg import pq

    require(
        psycopg.__version__ == "3.2.9"
        and importlib.metadata.version("psycopg-binary") == "3.2.9"
        and pq.__impl__ == "binary",
        "Install psycopg[binary]==3.2.9",
    )
    profile = json.loads(args.profile.read_text())
    validate(profile, args.sku_start)
    manifest = args.wire_profile or args.profile.with_name("wire.json")
    spec = json.loads(manifest.read_text())
    for key in (
        "clients",
        "rounds",
        "warmup_per_round",
        "requests_per_round",
        "initial_stock",
        "quantity",
        "spread_skus",
        "workloads",
        "seed",
    ):
        require(
            spec[key] == profile[key],
            "Wire manifest differs from shared workload: " + key,
        )
    require(
        spec["prepare"] is True
        and spec["autocommit"] is True
        and spec["driver"] == "psycopg[binary]==3.2.9"
        and spec["protocol"] == "PostgreSQL TCP without HTTP"
        and spec["statement"] == "SELECT result,balance FROM reserve_stock($1,$2,$3)",
        "Wire manifest does not match this collector",
    )

    def connect():
        return psycopg.connect(
            args.database, autocommit=True, client_encoding="UTF8", connect_timeout=15
        )

    cursor = args.sku_start
    rounds = []
    args.output.mkdir(parents=True, exist_ok=False)
    with connect() as admin, (args.output / "latencies.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        require(
            admin.execute("SELECT inet_client_addr() IS NOT NULL").fetchone()[0],
            "TCP connection required",
        )
        state = admin.execute(
            "SELECT version(),current_setting('fsync'),current_setting('synchronous_commit'),"
            "current_setting('full_page_writes')"
        ).fetchone()
        require(all(value == "on" for value in state[1:]), "Durability checks failed")
        for i in range(profile["rounds"]):
            workloads = [("hot", 1), ("spread", profile["spread_skus"])]
            if i % 2:
                workloads.reverse()
            for workload, width in workloads:
                seed = profile["seed"] + 4 * i + (2 if workload == "spread" else 0)
                metrics, raw = trial(connect, admin, cursor, width, profile, seed)
                cursor += 2 * width
                writer.writerows((i + 1, workload, VARIANT, *r) for r in raw)
                f.flush()
                rounds.append(
                    {
                        "round": i + 1,
                        "workload": workload,
                        "variant": VARIANT,
                        **metrics,
                    }
                )
                print(
                    f"{i+1}/{profile['rounds']} {workload} {VARIANT}: {metrics['requests_per_second']:.1f} req/s",
                    flush=True,
                )
    summary = []
    for workload in profile["workloads"]:
        group = [r for r in rounds if r["workload"] == workload]
        summary.append(
            {
                "workload": workload,
                "variant": VARIANT,
                "rounds": len(group),
                **{k: statistics.median(r[k] for r in group) for k in METRICS},
            }
        )
    result = {
        "profile": profile,
        "profile_sha256": file_hash(args.profile),
        "variant": VARIANT,
        "postgres": dict(
            zip(("version", "fsync", "synchronous_commit", "full_page_writes"), state)
        ),
        "psycopg": psycopg.__version__,
        "libpq_version": pq.version(),
        "libpq_impl": pq.__impl__,
        "python": sys.version,
        "platform": platform.platform(),
        "prepared": True,
        "autocommit": True,
        "sql": QUERY,
        "metrics": "Client to PostgreSQL wire, complete result fetch, no HTTP. Throughput from the warm barrier to final fetch. Median of the six round throughputs and nearest-rank P95/P99 values.",
        "raw_csv_sha256": file_hash(args.output / "latencies.csv"),
        "summary": summary,
        "rounds": rounds,
    }
    result["wire_profile_sha256"] = file_hash(manifest)
    (args.output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    audit(args.output)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if type(exc).__module__.startswith("psycopg"):
            raise SystemExit(
                f"PostgreSQL operation failed ({type(exc).__name__}, SQLSTATE {exc.sqlstate})"
            ) from None
        raise
