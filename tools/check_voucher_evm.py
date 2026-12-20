"""Replay the shared voucher scenarios against mined transactions and raw EVM storage."""
import ast
import csv
import json
from pathlib import Path
import subprocess
import sys

from eth_abi import decode, encode
from eth_tester.exceptions import TransactionFailed
from eth_utils import keccak

from sated.evm import compile_yul

ROOT = Path(__file__).resolve().parents[1]
ZERO = "0x" + "00" * 20


def reverted(call):
    try:
        call()
    except TransactionFailed as exc:
        # eth-tester exposes the EVM revert buffer as the repr of a bytes object.
        data = ast.literal_eval(str(exc))
        if not isinstance(data, bytes):
            raise AssertionError(f"missing EVM revert data: {exc}") from exc
        return data
    raise AssertionError("expected an EVM revert")


def calldata(signature, types=(), args=()):
    return "0x" + (keccak(text=signature)[:4] + encode(types, args)).hex()


def replay_vouchers(vm, work, artifact=None, *, vyper_layout=False):
    if artifact is None:
        artifact_path = work / "voucher.json"
        subprocess.run([sys.executable, ROOT / "tools/build_voucher.py", "--target", "evm", "-o", artifact_path],
                       check=True, capture_output=True)
        artifact = json.loads(artifact_path.read_text())
    actors = dict(zip(("issuer", "alice", "bob"), vm.get_accounts()[:3]))
    actors["zero"] = ZERO
    issuer = actors["issuer"]

    def send(sender, **tx):
        return vm.get_transaction_receipt(vm.send_transaction({"from": sender, "gas": 2_000_000, **tx}))

    deployment = send(issuer, data=artifact["bytecode"])
    assert deployment["status"] == 1
    address = deployment["contract_address"]
    assert vm.get_code(address) == artifact["deployedBytecode"]

    def view(signature, outputs, types=(), args=()):
        data = vm.call({"from": issuer, "to": address, "data": calldata(signature, types, args)})
        return decode(outputs, bytes.fromhex(data[2:]))

    with (ROOT / "tests/voucher_cases.csv").open() as stream:
        cases = list(csv.DictReader(stream))
    ids = {c["id"]: c["id"].encode().ljust(32, b"\x00") for c in cases}
    expected = {key: (ZERO, 0) for key in ids}
    def slot_of(key):
        pair = encode(["bytes32", "uint256"], [key, 2 if vyper_layout else 1])
        if vyper_layout:
            pair = pair[32:] + pair[:32]
        return int.from_bytes(keccak(pair), "big")

    issuer_slot = 1 if vyper_layout else 0
    slots = [issuer_slot, *(slot_of(key) for key in ids.values())]
    gas = []

    def snapshot():
        return tuple(vm.get_storage_at(address, hex(slot)) for slot in slots)

    def check_state():
        assert view("issuer()", ["address"])[0] == issuer.lower()
        assert int(vm.get_storage_at(address, hex(issuer_slot)), 16) == int(issuer, 16)
        for (key, id_bytes), slot in zip(ids.items(), slots[1:], strict=True):
            holder, state = expected[key]
            assert view("voucher(bytes32)", ["address", "uint8"], ["bytes32"], [id_bytes]) == (holder, state)
            assert int(vm.get_storage_at(address, hex(slot)), 16) == ((state << 160) | int(holder, 16))

    check_state()
    rejected = 0
    for case in cases:
        key, actor = case["id"], actors[case["actor"]]
        issue = case["operation"] == "issue"
        if issue:
            holder = actors[case["recipient"]].lower()
            data = calldata("issue(bytes32,address)", ["bytes32", "address"], [ids[key], holder])
        else:
            data = calldata("redeem(bytes32)", ["bytes32"], [ids[key]])
        before = snapshot()
        receipt = send(actor, to=address, data=data)
        gas.append({**case, "gas": receipt["gas_used"]})
        if case["outcome"] == "reject":
            assert receipt["status"] == 0 and before == snapshot(), case
            # Malformed holder is an ABI-level rejection. Policy faults carry
            # the same public error code and source-site index across all ports.
            expected_fault = (b"" if issue and case["recipient"] == "zero" else
                              keccak(text="SatedFault(uint8,uint32)")[:4] + encode(["uint8","uint32"], [1,1]))
            assert reverted(lambda: vm.call({"from": actor, "to": address, "data": data})) == expected_fault
            rejected += 1
        else:
            assert receipt["status"] == 1, case
            expected[key] = (holder, 1) if issue else (expected[key][0], 2)
        check_state()

    # A payable or malformed invocation must not mutate even an unused ID.
    extra_id = b"D".ljust(32, b"\x00")
    slots.append(slot_of(extra_id))
    data = calldata("issue(bytes32,address)", ["bytes32", "address"], [extra_id, issuer])
    for payload, value in [(data, 1), (data[:-2], 0), (data + "00", 0),
                           (data[:74] + "ff" * 12 + data[-40:], 0), ("0x00000000", 0)]:
        before = snapshot()
        assert send(issuer, to=address, data=payload, value=value)["status"] == 0
        assert before == snapshot()
    # A contract holder can submit two redemptions in one transaction. Forward
    # each 36-byte call to this one voucher deployment and propagate a failure.
    batch_source = """
object "Sated" {
    code { datacopy(0, dataoffset("Runtime"), datasize("Runtime")) return(0, datasize("Runtime")) }
    object "Runtime" { code {
        if iszero(or(eq(calldatasize(), 36), eq(calldatasize(), 72))) { revert(0, 0) }
        for { let i := 0 } lt(i, calldatasize()) { i := add(i, 36) } {
            calldatacopy(0, i, 36)
            if iszero(call(gas(), VOUCHER, 0, 0, 36, 0, 0)) { revert(0, 0) }
        }
        stop()
    } }
}"""
    batch_init, _ = compile_yul(batch_source.replace("VOUCHER", address.lower()))
    batch_deploy = send(issuer, data=batch_init)
    assert batch_deploy["status"] == 1
    batch_holder = batch_deploy["contract_address"]
    issue = calldata("issue(bytes32,address)", ["bytes32", "address"], [extra_id, batch_holder])
    redeem = calldata("redeem(bytes32)", ["bytes32"], [extra_id])
    assert send(issuer, to=address, data=issue)["status"] == 1
    before = snapshot()
    assert send(actors["alice"], to=batch_holder, data=redeem + redeem[2:])["status"] == 0
    assert snapshot() == before
    assert send(actors["alice"], to=batch_holder, data=redeem)["status"] == 1
    assert view("voucher(bytes32)", ["address", "uint8"], ["bytes32"], [extra_id]) == (batch_holder.lower(), 2)
    return {"scenarios": len(cases), "rejected_with_unchanged_storage": rejected,
            "transactions": gas, "deployment_gas": deployment["gas_used"],
            "runtime_bytes": (len(artifact["deployedBytecode"])-2)//2,
            "creation_bytes": (len(artifact["bytecode"])-2)//2, "additional_invalid_calls": 5, "batch_rollback": True}
