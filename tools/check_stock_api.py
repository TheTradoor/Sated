"""Replay the frozen reservation scenarios against each real HTTP and PostgreSQL path."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import subprocess
import threading
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/stock-api/scenarios.json"


def sql(statement):
    return subprocess.check_output(
        ["psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-c", statement], text=True
    ).strip()


def post(port, body):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request(
            "POST",
            "/reservations",
            json.dumps(body),
            {"Content-Type": "application/json"},
        )
        reply = connection.getresponse()
        return reply.status, json.loads(reply.read())
    finally:
        connection.close()


@contextmanager
def server(binary, mode, fault_id=None):
    env = os.environ.copy()
    env.pop("STOCK_TEST_EXIT_AFTER_COMMIT", None)
    if fault_id:
        env["STOCK_TEST_EXIT_AFTER_COMMIT"] = fault_id
    proc = subprocess.Popen(
        [binary, mode, "127.0.0.1:0"], env=env, stdout=subprocess.PIPE, text=True
    )
    try:
        line = proc.stdout.readline().strip()
        if not line.startswith("Listening on 127.0.0.1:"):
            raise RuntimeError(f"{mode} failed to start: {line}")
        yield proc, int(line.rsplit(":", 1)[1])
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)
        proc.stdout.close()


def race(port, orders):
    start = threading.Barrier(len(orders))

    def one(order):
        start.wait(timeout=10)
        return post(port, order)

    with ThreadPoolExecutor(max_workers=len(orders)) as pool:
        return list(pool.map(one, orders))


def replay(binary, mode, index, case, port):
    name = case["name"]
    # Each case uses new SKUs and keys. Do not erase earlier results to allow a retry.
    sku = 10 + index * 2
    key = str(uuid5(NAMESPACE_URL, f"stock-api:{mode}:{name}"))
    request = {"request_id": key, "sku": sku, "quantity": case.get("quantity", 1)}
    sql(f"INSERT INTO inventory VALUES ({sku},{case['initial']})")

    def state():
        return int(sql(f"SELECT available FROM inventory WHERE sku={sku}"))

    def journal():
        return json.loads(
            sql(
                f"""SELECT coalesce(json_agg(json_build_array(request_id,sku,quantity,outcome,remaining)
            ORDER BY request_id),'[]') FROM reservations WHERE sku={sku}"""
            )
        )

    def expected(order, status, remaining):
        return (
            201 if status == "reserved" else 409,
            {**order, "status": status, "remaining": remaining},
        )

    def check_journal(receipts):
        wanted = sorted(
            [b["request_id"], b["sku"], b["quantity"], b["status"], b["remaining"]]
            for _, b in receipts
        )
        assert journal() == wanted, name

    if name == "exact":
        result = post(port, request)
        assert result == expected(request, "reserved", case["final"])
        assert post(port, request) == result
        check_journal([result])
    elif name == "shortage_after_restock":
        denial = post(port, request)
        assert denial == expected(request, "out_of_stock", case["initial"])
        sql(f"UPDATE inventory SET available={case['restock']} WHERE sku={sku}")
        assert post(port, request) == denial
        check_journal([denial])
    elif name == "id_conflicts":
        sql(f"INSERT INTO inventory VALUES ({sku+1},{case['other_initial']})")
        first = post(port, request)
        assert first == expected(request, "reserved", case["final"])
        for changed in [
            dict(request, quantity=request["quantity"] + 1),
            dict(request, sku=sku + 1),
        ]:
            assert post(port, changed) == (409, {"error": "idempotency_conflict"})
        assert post(port, request) == first
        assert (
            int(sql(f"SELECT available FROM inventory WHERE sku={sku+1}"))
            == case["other_initial"]
        )
        check_journal([first])
    elif name == "last_unit":
        orders = [
            dict(request, request_id=str(uuid5(NAMESPACE_URL, key + str(i))))
            for i in range(case["clients"])
        ]
        replies = race(port, orders)
        assert sum(code == 201 for code, _ in replies) == case["accepted"]
        assert sum(code == 409 for code, _ in replies) == case["denied"]
        for order, reply in zip(orders, replies):
            assert reply == expected(
                order, "reserved" if reply[0] == 201 else "out_of_stock", 0
            )
            assert post(port, order) == reply
        check_journal(replies)
    elif name == "duplicate_race":
        replies = race(port, [request] * case["clients"])
        assert all(
            reply == expected(request, "reserved", case["final"]) for reply in replies
        )
        assert len(journal()) == case["accepted_reservations"]
        check_journal([replies[0]])
    elif name == "unknown_and_invalid":
        assert post(port, dict(request, sku=sku + 1)) == (404, {"error": "unknown_sku"})
        for change in [
            {"quantity": 0},
            {"quantity": -1},
            {"quantity": 2**31},
            {"sku": 0},
            {"request_id": "bad"},
            {"unexpected": 1},
        ]:
            assert post(port, dict(request, **change)) == (
                400,
                {"error": "invalid_request"},
            )
        assert sql(f"SELECT count(*) FROM reservations WHERE request_id='{key}'") == "0"
        check_journal([])
    elif name == "rollback":
        sql(
            f"""CREATE FUNCTION stock_test_fail() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN IF NEW.request_id='{key}' THEN RAISE EXCEPTION 'fixture failure'; END IF; RETURN NEW; END $$;
        CREATE TRIGGER stock_test_fail BEFORE INSERT ON reservations FOR EACH ROW EXECUTE FUNCTION stock_test_fail();"""
        )
        try:
            assert post(port, request) == (503, {"error": "database_unavailable"})
            assert state() == case["after_abort"]
            check_journal([])
        finally:
            sql(
                "DROP TRIGGER stock_test_fail ON reservations; DROP FUNCTION stock_test_fail();"
            )
        reply = post(port, request)
        assert reply == expected(request, "reserved", case["after_retry"])
        check_journal([reply])
    elif name == "lost_response":
        with server(binary, mode, key) as (dying, crash_port):
            try:
                post(crash_port, request)
            except (http.client.RemoteDisconnected, ConnectionResetError):
                pass
            else:
                raise AssertionError(
                    "Expected a disconnected client before the response"
                )
            assert dying.wait(timeout=10) == 86
        committed = expected(request, "reserved", case["final"])
        check_journal([committed])
        assert state() == case["final"]
        with server(binary, mode) as (_, retry_port):
            assert post(retry_port, request) == committed
        check_journal([committed])
    else:
        raise ValueError(f"Unknown scenario {name}")
    assert state() == case.get("final", case.get("after_retry"))
    return {
        "case": name,
        "variant": mode,
        "final_available": state(),
        "journal": journal(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    binary = str(Path(args.binary).resolve())
    protocol = json.loads(FIXTURE.read_text())
    for name, value in protocol["durability"].items():
        assert sql(f"SHOW {name}") == value
    assert sql("SHOW transaction_isolation") == protocol["isolation"]
    scenarios = protocol["cases"]
    results = []
    for index, mode in enumerate(["sated", "rust", "sql"]):
        with server(binary, mode) as (_, port):
            for j, case in enumerate(scenarios):
                results.append(
                    replay(binary, mode, index * len(scenarios) + j, case, port)
                )
    args.output.write_text(json.dumps(results, indent=2) + "\n")
    print(f"{len(results)} frozen reservation cases passed")


if __name__ == "__main__":
    main()
