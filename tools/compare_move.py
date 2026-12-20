"""Replay signed voucher transactions against two independent offline Aptos sessions."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "move"
ACTORS = ("issuer", "alice", "bob")


def local_cli(*args):
    # Everything the VM needs is on disk, including genesis and the standard library.
    env = dict(os.environ, APTOS_DISABLE_TELEMETRY="true", NO_PROXY="", no_proxy="")
    env.pop("APTOS_FORCE_ENABLE_TELEMETRY", None)
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        env[name] = env[name.upper()] = "http://127.0.0.1:9"
    return subprocess.run(["aptos", *args], env=env, text=True, capture_output=True)


def aptos(*args):
    proc = local_cli(*args)
    if proc.returncode:
        raise RuntimeError(f"{args[0:2]}: {proc.stderr}\n{proc.stdout}")
    start = proc.stdout.index("{\n")
    return json.loads(proc.stdout[start:])["Result"]


def fixture_accounts(folder, actors=ACTORS):
    keys, addresses = {}, {}
    for i, name in enumerate(actors, 1):
        # Public deterministic test identities, used exclusively in offline sessions.
        path = folder / name
        aptos("key", "generate", "--key-type", "ed25519", "--random-seed", f"{i:064x}",
              "--output-file", path, "--assume-yes")
        public = bytes.fromhex(path.with_suffix(".pub").read_text())
        keys[name] = path
        addresses[name] = "0x" + hashlib.sha3_256(public + b"\x00").hexdigest()
    return keys, addresses


def replay(port, work, stdlib, policy, accounts, rows):
    keys, addresses = accounts
    issuer = addresses["issuer"]
    session = work / "session"
    pkg = work / "package"
    src = pkg / "sources"
    src.mkdir(parents=True)
    # The publish payload includes manifest bytes. Keep the dependency path machine-independent.
    (work / "move-stdlib").symlink_to(stdlib, target_is_directory=True)
    (pkg / "Move.toml").write_text(
        f'[package]\nname = "Voucher"\nversion = "1.0.0"\n[addresses]\nvoucher = "{issuer}"\n'
        '[dependencies]\nMoveStdlib = { local = "../move-stdlib" }\n')
    template = (FIXTURES / "voucher.move.in").read_text()
    (src / "registry.move").write_text(template.replace("    // POLICY", policy))
    aptos("move", "sim", "init", "--path", session)
    for address in addresses.values():
        aptos("move", "sim", "fund", "--session", session, "--account", address, "--amount", "1000000000")

    def transaction(action, sender, *args):
        return aptos("move", action, "--session", session, "--assume-yes", "--sender-account",
                     addresses[sender], "--private-key-file", keys[sender], "--gas-unit-price", "100",
                     "--max-gas", "200000", *args)

    publish = transaction("publish", "issuer", "--package-dir", pkg, "--included-artifacts", "none")
    if publish.get("success") is not True:
        raise ValueError(publish["vm_status"])
    binary = (pkg / "build/Voucher/bytecode_modules/registry.mv").read_bytes()
    records, transactions = {}, []
    for op, ident, actor, recipient, expected in rows:
        issuing = op == "issue"
        address = addresses.get(recipient, "0x0")
        if op not in ("issue", "redeem") or (recipient not in addresses and recipient not in ("zero", "-")):
            raise ValueError((op, recipient))
        res = transaction("run", actor, "--function-id", issuer + "::registry::apply", "--args",
                          "bool:" + str(issuing).lower(), "string:" + ident, "address:" + address)
        ok = expected == "ok"
        if expected not in ("reject", "ok") or res.get("success") is not ok or res["gas_used"] <= 0:
            raise ValueError((port, ident, expected, res))
        if ok:
            records[ident] = (address, 1) if issuing else (records[ident][0], 2)
        else:
            code = 2 if issuing and recipient == "zero" else 1
            if "::registry:" not in res["vm_status"] or f"(0x{code:x})" not in res["vm_status"]:
                raise ValueError((port, ident, res["vm_status"]))
        resource = aptos("move", "sim", "view-resource", "--session", session, "--account", issuer,
                         "--resource", issuer + "::registry::Registry")
        observed = [(bytes.fromhex(v["id"][2:]).decode(), v["holder"], v["state"])
                    for v in resource["records"]]
        if len(observed) != len(records) or {k: (h, s) for k, h, s in observed} != records:
            raise ValueError((port, ident, records, observed))
        transactions.append({"case": ",".join((op, ident, actor, recipient, expected)),
                             "gas": res["gas_used"], "status": res["vm_status"]})
    scripts = pkg / "scripts"
    scripts.mkdir()
    (scripts / "double_redeem.move").write_bytes((FIXTURES / "double_redeem.move").read_bytes())
    aptos("move", "compile", "--package-dir", pkg)
    compiled, = (pkg / "build/Voucher/bytecode_scripts").glob("*.mv")
    target = issuer + "::registry::apply"
    issue = transaction("run", "issuer", "--function-id", target, "--args",
                        "bool:true", "string:atomic", "address:" + addresses["alice"])
    if issue.get("success") is not True:
        raise ValueError(issue)

    def snapshot():
        return aptos("move", "sim", "view-resource", "--session", session, "--account", issuer,
                     "--resource", issuer + "::registry::Registry")

    before = snapshot()
    double = transaction("run-script", "alice", "--compiled-script-path", compiled, "--args", "string:atomic")
    if (double.get("success") is not False or "::registry: E_TRANSITION(0x1)" not in double["vm_status"]
            or snapshot() != before):
        raise ValueError(("atomic rejection", double))
    single = transaction("run", "alice", "--function-id", target, "--args", "bool:false", "string:atomic", "address:0x0")
    if single.get("success") is not True:
        raise ValueError(single)
    expected = before["records"][-1]
    if expected != {"id": "0x" + b"atomic".hex(), "holder": addresses["alice"], "state": 1}:
        raise ValueError(expected)
    expected["state"] = 2
    if snapshot() != before:
        raise ValueError("incorrect state after retry")
    return {"module_bytes": len(binary), "module_sha256": hashlib.sha256(binary).hexdigest(),
            "publish_gas": publish["gas_used"], "transactions": transactions, "atomic_rollback_and_retry": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stdlib", type=Path, help="pinned Aptos framework move-stdlib directory")
    args = parser.parse_args()
    generated = subprocess.check_output([sys.executable, "-m", "sated", "emit-move",
                                         "examples/portable/voucher.sated", "transition", "--stateful"],
                                        cwd=ROOT, text=True)
    with (ROOT / "tests/voucher_cases.csv").open() as stream:
        rows = list(csv.reader(stream))[1:]
    with (ROOT / "tests/voucher_holdout.csv").open() as stream:
        holdout = list(csv.reader(stream))[1:]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        accounts = fixture_accounts(folder)
        results = {port: replay(port, folder / port, args.stdlib.resolve(), policy, accounts, rows + holdout)
                   for port, policy in (("sated", generated), ("move", (FIXTURES / "handwritten.move.inc").read_text()))}
        arithmetic = folder / "arithmetic"
        (arithmetic / "sources").mkdir(parents=True)
        (arithmetic / "sources/arithmetic.move").write_bytes((FIXTURES / "arithmetic.move").read_bytes())
        (arithmetic / "Move.toml").write_text(
            '[package]\nname = "Safety"\nversion = "1.0.0"\n[addresses]\nsafety = "0x42"\n'
            f'[dependencies]\nMoveStdlib = {{ local = {json.dumps(str(args.stdlib.resolve()))} }}\n')
        sparse = subprocess.check_output([sys.executable, "-m", "sated", "emit-move",
                                          FIXTURES / "sparse.sated", "rule"], cwd=ROOT, text=True)
        (arithmetic / "sources/sparse.move").write_text(
            "module safety::sparse {\n" + sparse
            + "#[test] fun admitted() { assert!(sated_rule(2, false) == 2u128, 99) }\n"
              "#[test, expected_failure(abort_code = 1, location = Self)]\n"
              "fun denied() { let _ = sated_rule(3, true); }\n}\n")
        tests = local_cli("move", "test", "--package-dir", arithmetic)
        if tests.returncode or "Total tests: 8; passed: 8; failed: 0" not in tests.stdout:
            raise ValueError(tests.stdout + tests.stderr)
        results["arithmetic_tests"] = [line.strip() for line in tests.stdout.splitlines() if "[ PASS " in line and "::arithmetic::" in line]
        results["sparse_emitter_tests"] = [line.strip() for line in tests.stdout.splitlines()
                                           if "[ PASS " in line and "::sparse::" in line]
    for group, subset in (("gas_comparison", slice(0, len(rows))), ("holdout", slice(len(rows), None))):
        differences = [a["gas"] - b["gas"] for a, b in zip(results["sated"]["transactions"][subset],
                                                            results["move"]["transactions"][subset], strict=True)]
        results[group] = {"wins": sum(v < 0 for v in differences), "ties": differences.count(0),
                          "losses": sum(v > 0 for v in differences)}
        if max(differences) > 0:
            raise ValueError(f"Move VM gas regressed on {group}: {differences}")
    if results["sated"]["module_bytes"] > results["move"]["module_bytes"]:
        raise ValueError("generated voucher module grew beyond the handwritten reference")
    version = local_cli("--version")
    version.check_returncode()
    results["cli"] = version.stdout.strip()
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
