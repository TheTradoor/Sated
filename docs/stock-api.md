# Stock reservation over HTTP

The example hosts the Sated inventory contract in a Rust HTTP service. It compares the generated policy with handwritten checked Rust and a PostgreSQL function that performs a conditional update. All three variants use the same Axum HTTP/JSON interface, schema, durable database, driver, eight-connection pool and client. The SQL measurement includes the HTTP adapter. The same SQL function is independently callable inside PostgreSQL.

## Run

Use Linux, Python 3.12 or 3.13, rustc and Cargo 1.100.1, psql, and an empty local PostgreSQL 17 database. Set DATABASE_URL to its connection string. Keep this reference service on a trusted loopback network. Authentication and transport security belong to the application that exposes it.

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f examples/stock-api/schema.sql
psql "$DATABASE_URL" -c 'INSERT INTO inventory(sku,available) VALUES (1,5)'
cargo run --locked --release --manifest-path examples/stock-api/Cargo.toml -- sated 127.0.0.1:8080
```

```sh
curl -i http://127.0.0.1:8080/reservations \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"08a42e41-7642-498b-b4e0-e9ad650fa292","sku":1,"quantity":2}'
```

The response is HTTP 201 with the request ID, SKU, quantity, status `reserved` and remaining stock `3`. Repeating the same payload returns that receipt even after stock changes. Supported SKU and quantity are integers from 1 through 2,147,483,647. Stock is a nonnegative signed 32-bit count. Multiple application instances can share the database.

| HTTP | Meaning |
| --- | --- |
| 201 | Reserved or replay of that reservation |
| 409 | Durable shortage (out_of_stock) or request ID reused with different inputs (idempotency_conflict) |
| 400 / 404 | Invalid input / unknown SKU. Neither claims the request ID. |
| 503 | Database operation failed. Retry with the original request ID to resolve an uncertain outcome. |

PostgreSQL serializes identical request keys with a transaction-scoped advisory lock. Checking the journal in the statement after acquiring the lock sees a completed competitor at READ COMMITTED. Hash collisions only serialize unrelated requests. A stock row lock, policy decision and journal entry share a transaction. The SQL variant starts with a conditional update and only takes an additional lock/read on its unsuccessful path. The returned remaining stock is the immutable snapshot recorded with the decision.

## Reproduce the comparison

In a **fresh empty database**, with DATABASE_URL exported, run:

```sh
python -m pip install -r tests/stock-api/requirements.txt
python tools/run_stock_api.py --output /tmp/stock-evidence
python -m sated prove examples/portable/inventory.sated reserve --witness 12 5 --json
```

The runner installs the schema, builds the API, tests every frozen scenario, benchmarks all three HTTP modes and the direct SQL connection, then checks the raw samples, persisted balances and journal. The fault-injection binary is separate from the measured release binary. Injecting a journal failure tests rollback after the inventory change. Terminating a server after commit and before its HTTP response tests an ambiguous client outcome and same-key recovery on a fresh server process. The Lean theorem covers the source-level inventory arithmetic; transaction and HTTP guarantees are exercised against the real host.

See [scenarios](../tests/stock-api/scenarios.json) and [load profile](../tests/stock-api/load.json). Each of six rounds measures 1,024 successful reservations after 128 warmups with eight persistent clients. One workload shares one SKU; the other spreads orders evenly across 64. Inputs have the same quantities and SKU distribution across modes, using disjoint row and request IDs. The run balances all six variant orders, records full-response latency and checks every persisted receipt and final stock. The summaries report median throughput and median round P95/P99 (nearest-rank). Raw rounds and request samples are published by the [stock API workflow](https://github.com/TheTradoor/Sated/actions/workflows/stock-api.yml). Hardware, durability settings, client overhead and the fraction of contended or rejected operations affect results.

## Measured HTTP results

[Workflow run 50852811851](https://github.com/TheTradoor/Sated/actions/runs/50852811851) measured revision `972d3d5` on a Linux runner with four logical CPUs. The table gives the median of six rounds per cell. To reproduce the unrounded values from the [CI artifact](https://github.com/TheTradoor/Sated/actions/runs/50852811851/artifacts/17460587198), extract it and run `python3 tools/audit_stock_results.py /path/to/extracted/load` from the repository.

| SKU distribution | HTTP policy | Requests/s | P95 (ms) | P99 (ms) |
| --- | --- | ---: | ---: | ---: |
| One SKU | Sated | 2,375 | 8.82 | 13.66 |
| One SKU | Rust | 2,364 | 8.59 | 13.40 |
| One SKU | PostgreSQL | 4,902 | 2.82 | 3.68 |
| 64 SKUs | Sated | 4,168 | 2.87 | 3.52 |
| 64 SKUs | Rust | 4,162 | 2.97 | 3.63 |
| 64 SKUs | PostgreSQL | 5,061 | 2.83 | 3.62 |

All eight frozen correctness scenarios passed for each HTTP policy. In the last-unit race, one of eight distinct requests reserved the unit and seven recorded a shortage. Eight concurrent requests with a shared key in the duplicate race produced a single journal row. After a lost response, retrying on a fresh server returned the committed receipt with one unit remaining. A shortage replay after restocking returned the original balance of two and left the new stock of eight untouched.

## Direct PostgreSQL control

The SQL variant is callable without a running API. In psql, use the same database and request ID as the curl example to read its committed receipt.

```sql
SELECT result, balance
FROM reserve_stock('08a42e41-7642-498b-b4e0-e9ad650fa292', 1, 2);
```

After the HTTP load, the replay also measures this statement over eight persistent PostgreSQL connections, with prepared statements and autocommit. Its separate [wire protocol fixture](../tests/stock-api/wire.json) holds the input distribution and durability settings fixed. HTTP numbers include JSON, the server and its connection pool. The wire output measures the interval from sending the database command to receiving its committed response. Report this control separately.
