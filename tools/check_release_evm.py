"""Replay an actual funded EVM deployment in both approval orders."""

import csv
from itertools import groupby
import json
from pathlib import Path
import sys
from eth_abi import encode
from eth_tester import EthereumTester, PyEVMBackend
from eth.vm.forks.shanghai import ShanghaiVM
from eth_utils import keccak

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sated.evm import compile_yul


def replay(artifact):
    vm = EthereumTester(PyEVMBackend(vm_configuration=((0, ShanghaiVM),)))
    owner, outsider, payee = vm.get_accounts()[:3]
    amount = 250_000

    def send(**tx):
        return vm.get_transaction_receipt(
            vm.send_transaction({"from": owner, "gas": 2_000_000, **tx})
        )

    # Two independently owned contract accounts submit atomic batches as the same caller.
    def wallet(controller):
        code = """object "Sated" { code {
            datacopy(0,dataoffset("Runtime"),datasize("Runtime")) return(0,datasize("Runtime"))
        } object "Runtime" { code {
            if iszero(eq(caller(),CONTROLLER)) {revert(0,0)}
            let target := calldataload(0)
            let count := calldataload(32)
            if or(iszero(eq(calldatasize(),64)),gt(count,2)) {revert(0,0)}
            mstore(0,shl(224,SELECTOR))
            for {let i:=0} lt(i,count) {i:=add(i,1)} {
                if iszero(call(gas(),target,0,0,4,0,0)) {revert(0,0)}
            }
        } } }"""
        init, _ = compile_yul(
            code.replace("CONTROLLER", controller.lower()).replace("SELECTOR", approve)
        )
        receipt = send(data=init)
        assert receipt["status"] == 1
        return receipt["contract_address"]

    approve = "0x" + keccak(text="approve()")[:4].hex()
    state = "0x" + keccak(text="state()")[:4].hex()
    people = vm.get_accounts()[3:5]
    first, second = map(wallet, people)

    def deploy(keys, value):
        args = encode(["address"] * 3, keys).hex()
        return send(data=artifact["bytecode"] + args, value=value)

    assert deploy([first, first, payee], amount)["status"] == 0
    assert deploy([first, second, payee], 0)["status"] == 0
    rows = list(csv.DictReader((ROOT / "tests/release_cases.csv").open()))
    for _, seq in groupby(rows, key=lambda r: r["sequence"]):
        init = deploy([first, second, payee], amount)
        assert init["status"] == 1
        escrow = init["contract_address"]
        assert vm.get_code(escrow) == artifact["deployedBytecode"]
        before = vm.get_balance(payee)
        for r in seq:
            if r["actor"] == "other":
                receipt = send(to=escrow, data=approve, **{"from": outsider})
            else:
                index = 0 if r["actor"] == "first" else 1
                payload = encode(["address", "uint256"], [escrow, int(r["calls"])])
                receipt = send(
                    to=[first, second][index], data="0x" + payload.hex(), **{"from": people[index]}
                )
            assert receipt["status"] == int(r["accepted"]), r
            assert int(vm.call({"from": owner, "to": escrow, "data": state}), 16) == int(
                r["state"]
            ), r
            paid = amount * int(r["paid"])
            assert (
                vm.get_balance(escrow) == amount - paid and vm.get_balance(payee) == before + paid
            ), r
    # A recipient may refuse a payout. That transaction must retain both the
    # deposit and the previous approval so the caller can safely retry.
    reject_init, _ = compile_yul(
        'object "Sated" {code {datacopy(0,dataoffset("Runtime"),datasize("Runtime")) return(0,datasize("Runtime"))} object "Runtime" {code {revert(0,0)}}}'
    )
    rejecting = send(data=reject_init)["contract_address"]
    escrow = deploy([people[0], people[1], rejecting], amount)["contract_address"]
    assert send(to=escrow, data=approve, **{"from": people[0]})["status"] == 1
    for _ in range(2):
        assert send(to=escrow, data=approve, **{"from": people[1]})["status"] == 0
        assert int(vm.call({"from": owner, "to": escrow, "data": state}), 16) == 1
        assert vm.get_balance(escrow) == amount and vm.get_balance(rejecting) == 0
    print(
        json.dumps(
            {
                "target": "Shanghai",
                "scenarios": len(rows),
                "amount_wei": amount,
                "refused_payout_rollback": True,
                "atomic_batches": sum(r["calls"] == "2" for r in rows),
                "runtime_bytes": (len(artifact["deployedBytecode"]) - 2) // 2,
            }
        )
    )


if __name__ == "__main__":
    replay(json.loads(Path(sys.argv[1]).read_text()))
