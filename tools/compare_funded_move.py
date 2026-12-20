"""Replay the frozen funded-release scenarios against two offline Aptos packages."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from build_funded_move import DEFAULT_TRANSITION, HANDWRITTEN, HOST, ROOT, load_funded_policy, package
from funded_profile import historical
from compare_move import aptos, fixture_accounts, local_cli

FIXED = ROOT / "tests/funded"
PRIMARY_STORE = ROOT / "tests/move/funded_primary_store.move.in"
FUSED_MOVE = ROOT / "tests/move/funded_fused.move.in"
STATE_FIRST_MOVE = ROOT / "tests/move/funded_state_first.move.in"
ACTORS = ("funder", "first", "second", "payee", "other")
INITIAL = 1_000_000_000
PRICE = 100


def load_protocol():
    for line in (FIXED / "frozen.sha256").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"frozen fixture changed: {name}")
    config = json.loads((FIXED / "protocol.json").read_text())
    cases = {}
    for cohort in ("primary", "holdout"):
        with (ROOT / config[cohort]).open() as stream:
            cases[cohort] = list(csv.DictReader(stream))
    return config, cases


def transaction(session, keys, addresses, sender, action, *args):
    receipt = aptos("move", action, "--session", session, "--assume-yes", "--sender-account",
                 addresses[sender], "--private-key-file", keys[sender], "--gas-unit-price", str(PRICE),
                 "--max-gas", "200000", *args)
    index = json.loads((session / "config.json").read_text())["ops"] - 1
    operation, = (path for path in session.iterdir() if path.name.startswith(f"[{index}] "))
    fee = json.loads((operation / "summary.json").read_text())["execute_transaction"]["fee_statement"]
    if fee["total_charge_gas_units"] != receipt["gas_used"]:
        raise ValueError("offline fee statement differs from receipt")
    return {**receipt, "fees": fee}


def outcome(receipt, code=None):
    expected = code is None
    if (receipt.get("success") is not expected or receipt["gas_used"] <= 0
            or receipt["gas_unit_price"] != PRICE):
        raise ValueError(receipt)
    if not expected and ("::two_approvals:" not in receipt["vm_status"]
                         or f"(0x{code:x})" not in receipt["vm_status"]):
        raise ValueError(receipt["vm_status"])


def wallets(session, addresses):
    result = {}
    for name, addr in addresses.items():
        value, = aptos("move", "view", "--session", session, "--function-id", "0x1::coin::balance",
                       "--type-args", "0x1::aptos_coin::AptosCoin", "--args", "address:" + addr)
        result[name] = int(value)
    return result


def replay(port, work, framework, keys, addresses, policy, config, cases, *, host=HOST, transition=DEFAULT_TRANSITION):
    funder = addresses["funder"]
    pkg = work / "package"
    work.mkdir()
    package(pkg, framework, funder, policy, host=host, transition=transition)
    base = work / "genesis"
    aptos("move", "sim", "init", "--path", base)
    for address in addresses.values():
        aptos("move", "sim", "fund", "--session", base, "--account", address, "--amount", str(INITIAL))
    deploy = transaction(base, keys, addresses, "funder", "publish", "--package-dir", pkg,
                         "--included-artifacts", "none")
    outcome(deploy)
    binary = (pkg / "build/FundedRelease/bytecode_modules/two_approvals.mv").read_bytes()
    (pkg / "scripts").mkdir()
    shutil.copyfile(ROOT / "tests/move/double_approve.move", pkg / "scripts/double.move")
    aptos("move", "compile", "--package-dir", pkg)
    script, = (pkg / "build/FundedRelease/bytecode_scripts").glob("*.mv")
    setup_wallets = {actor: INITIAL for actor in ACTORS}
    setup_wallets["funder"] -= deploy["gas_used"] * PRICE
    if wallets(base, addresses) != setup_wallets:
        raise ValueError("unexpected APT balances after publish")
    prefix = funder + "::two_approvals::"

    def resource(session):
        return aptos("move", "sim", "view-resource", "--session", session, "--account", funder,
                     "--resource", prefix + "Escrow")

    def fund(session, who, second, payee, amount):
        return transaction(session, keys, addresses, "funder", "run", "--function-id", prefix + "open",
                           "--args", "address:" + addresses[who], "address:" + addresses[second],
                           "address:" + addresses[payee], f"u64:{amount}")

    invalid = {}
    invalid_session = shutil.copytree(base, work / "invalid")
    expected = setup_wallets.copy()
    configs = {"zero_amount": ("first","second","payee",0), "same_approvers": ("first","first","payee",250000),
               "payee_is_approver": ("first","second","second",250000)}
    for case in config["invalid_open"]:
        rec = fund(invalid_session, *configs[case])
        outcome(rec, 2)
        expected["funder"] -= rec["gas_used"] * PRICE
        if resource(invalid_session) is not None or wallets(invalid_session, addresses) != expected:
            raise ValueError((port, case, "invalid configuration changed funds or created escrow"))
        invalid[case] = rec["gas_used"]

    result = {"module_bytes": len(binary), "module_sha256": hashlib.sha256(binary).hexdigest(),
              "publish_gas": deploy["gas_used"], "publish_fees": deploy["fees"], "invalid_open_gas": invalid,
              "open_gas": {}, "open_fees": {}}
    # Separate lifecycle checks do not enter the frozen primary or holdout scores.
    guard_session = shutil.copytree(base, work / "lifecycle")
    before = wallets(guard_session, addresses)
    missing = transaction(guard_session, keys, addresses, "first", "run", "--function-id", prefix + "approve",
                          "--args", "address:" + funder)
    outcome(missing, 4)
    before["first"] -= PRICE * missing["gas_used"]
    if resource(guard_session) is not None or wallets(guard_session, addresses) != before:
        raise ValueError("missing escrow approval changed funds")
    opened = fund(guard_session, "first", "second", "payee", 1)
    outcome(opened)
    saved = resource(guard_session)
    before["funder"] -= 1 + PRICE * opened["gas_used"]
    duplicate = fund(guard_session, "second", "first", "other", 99)
    outcome(duplicate, 3)
    before["funder"] -= PRICE * duplicate["gas_used"]
    if saved != resource(guard_session) or wallets(guard_session, addresses) != before:
        raise ValueError("duplicate opening changed escrow or funds")
    result["lifecycle_gas"] = {"missing_escrow": missing["gas_used"], "duplicate_open": duplicate["gas_used"]}
    if host == PRIMARY_STORE:
        # The vault address can receive unsolicited APT. Pay only the escrowed principal.
        vault = saved["vault"]["self"]
        snapshot = {**addresses, "vault": vault}
        before["vault"] = 1
        donation = transaction(guard_session, keys, addresses, "other", "run",
                               "--function-id", "0x1::aptos_account::transfer", "--args",
                               "address:" + vault, "u64:7")
        outcome(donation)
        before["other"] -= 7 + PRICE * donation["gas_used"]
        before["vault"] += 7
        if resource(guard_session) != saved or wallets(guard_session, snapshot) != before:
            raise ValueError("unsolicited APT changed recorded principal or wallet totals")
        for who, state in (("first", 1), ("second", 3)):
            approval = transaction(guard_session, keys, addresses, who, "run", "--function-id", prefix + "approve",
                                   "--args", "address:" + funder)
            outcome(approval)
            before[who] -= PRICE * approval["gas_used"]
            if state == 3:
                before["payee"] += 1
                before["vault"] -= 1
            stored = {**saved, "state": state, "remaining": "0" if state == 3 else "1"}
            if resource(guard_session) != stored or wallets(guard_session, snapshot) != before:
                raise ValueError("surplus changed fixed payout")
        result["surplus_control"] = {"principal_octas": 1, "donated_octas": 7,
                                     "remaining_vault_octas": wallets(guard_session, {"vault": vault})["vault"]}
    for cohort, rows in cases.items():
        receipts = result[cohort] = []
        for group in dict.fromkeys(row["sequence"] for row in rows):
            session = shutil.copytree(base, work / group)
            amount = config["amounts"][group]
            initial = fund(session, "first", "second", "payee", amount)
            outcome(initial)
            result["open_gas"][group] = initial["gas_used"]
            result["open_fees"][group] = initial["fees"]
            expected = setup_wallets.copy()
            expected["funder"] -= amount + PRICE * initial["gas_used"]
            original = {"first": addresses["first"], "second": addresses["second"], "payee": addresses["payee"],
                        "state": 0, "funds": {"value": str(amount)}}
            vault = None
            if host == PRIMARY_STORE:
                initialized = resource(session)
                vault = initialized["vault"]["self"]
                result.setdefault("vault_addresses", {})[group] = vault
                if vault in addresses.values() or int(vault, 16) == 0:
                    raise ValueError("vault must be a separate account")
                del original["funds"]
                original.update(vault={"self": vault}, remaining=str(amount))
                if wallets(session, {"vault": vault})["vault"] != amount:
                    raise ValueError("vault did not receive the deposit")
            if resource(session) != original or wallets(session, addresses) != expected:
                raise ValueError((port, group, "funded setup did not match", resource(session)))
            previously_paid = 0
            for row in (r for r in rows if r["sequence"] == group):
                actor, count = row["actor"], int(row["calls"])
                if count == 1:
                    args = ("run", "--function-id", prefix + "approve")
                elif count == 2:
                    args = ("run-script", "--compiled-script-path", script)
                else:
                    raise ValueError(row)
                rec = transaction(session, keys, addresses, actor, *args, "--args", "address:" + funder)
                outcome(rec, None if row["accepted"] == "1" else 1)
                paid, state = int(row["paid"]), int(row["state"])
                expected[actor] -= rec["gas_used"] * PRICE
                expected["payee"] += (paid - previously_paid) * amount
                previously_paid = paid
                locked = amount * (1 - paid)
                stored = resource(session)
                actual = wallets(session, addresses)
                if vault is not None:
                    observed_locked = wallets(session, {"vault": vault})["vault"]
                    balance_field = {"remaining": str(locked)}
                else:
                    observed_locked = int(stored["funds"]["value"])
                    balance_field = {"funds": {"value": str(locked)}}
                if observed_locked != locked or stored != {**original, "state": state, **balance_field} or actual != expected:
                    raise ValueError((port, row, actual, expected, stored))
                receipts.append({**row, "gas": rec["gas_used"], "fees": rec["fees"], "status": rec["vm_status"], "locked_octas": observed_locked,
                                 "paid_octas": paid * amount, "wallets_octas": actual})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", type=Path)
    parser.add_argument("--artifact-dir", type=Path, help="save the verified Move modules")
    parser.add_argument("--primary-store", action="store_true",
                        help="measure experimental APT primary-store custody with the same two policies")
    args = parser.parse_args()
    host = PRIMARY_STORE if args.primary_store else HOST
    config, cases = load_protocol()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        keys, addresses = fixture_accounts(folder, ACTORS)
        kernel, ingress = load_funded_policy()
        ports = [("sated", kernel, host, ingress), ("move", HANDWRITTEN.read_text(), host, DEFAULT_TRANSITION)]
        if not args.primary_store:
            ports.extend([("fused_move", None, FUSED_MOVE, None), ("state_first_move", None, STATE_FIRST_MOVE, None)])
        results = {port: replay(port, folder / port, args.framework, keys, addresses, policy, config, cases, host=adapter,
                                transition=call) for port, policy, adapter, call in ports}
        if args.artifact_dir:
            args.artifact_dir.mkdir(parents=True, exist_ok=True)
            for port in results:
                binary = folder / port / "package/build/FundedRelease/bytecode_modules/two_approvals.mv"
                dest = args.artifact_dir / (port + ".mv")
                data = binary.read_bytes()
                if hashlib.sha256(data).hexdigest() != results[port]["module_sha256"]:
                    raise ValueError("rebuilt module differs from the published artifact")
                dest.write_bytes(data)
    def compare(cohort, control):
        deltas = [a["gas"] - b["gas"] for a, b in zip(results["sated"][cohort], results[control][cohort], strict=True)]
        return {"wins": sum(x < 0 for x in deltas), "ties": deltas.count(0), "losses": sum(x > 0 for x in deltas),
                "gas_delta": sum(deltas)}

    for cohort in cases:
        results[cohort + "_comparison"] = compare(cohort, "move")
    if "fused_move" in results:
        for port in ("fused_move", "state_first_move"):
            results[port + "_comparisons"] = {cohort: compare(cohort, port) for cohort in cases}
    keys = ("sequence", "actor", "calls", "accepted", "state", "paid")
    results["pr20"] = {port: historical("move", {
        cohort: [(",".join(r[k] for k in keys), r["gas"]) for r in results[port][cohort]]
        for cohort in cases}, size=results[port]["module_bytes"], opens=results[port]["open_gas"],
        publish=results[port]["publish_gas"]) for port, *_ in ports}
    version = local_cli("--version")
    version.check_returncode()
    results["cli"] = version.stdout.strip()
    results["custody"] = "primary_store" if args.primary_store else "coin"
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
