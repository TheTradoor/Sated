"""Deploy actual Sated build artifacts in a local Shanghai EVM and replay scalar calls."""
import argparse
import ast
from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from eth_abi import decode, encode
from eth_tester import EthereumTester, PyEVMBackend
from eth_tester.exceptions import TransactionFailed
from eth_utils import keccak
from eth.vm.forks.shanghai import ShanghaiVM

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.check_voucher_evm import replay_vouchers
from sated.modules import load_project
from sated.portable_ir import execute, lower_entry
from sated.runtime import Fault, Limit, Machine
from sated.syntax import MAX_INTEGER

# Expected public error ABI, checked independently of the emitter.
ERROR_SELECTOR = keccak(text="SatedFault(uint8,uint32)")[:4]
CODES = {"precondition": 1, "postcondition": 2, "overflow": 3, "underflow": 4,
         "division by zero": 5, "remainder by zero": 6, "call budget": 7}


def cli(*args):
    return subprocess.run([sys.executable, "-m", "sated", *map(str, args)], cwd=ROOT,
                          check=True, capture_output=True, text=True).stdout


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


class Replay:
    def __init__(self, work):
        self.work = work
        self.vm = EthereumTester(PyEVMBackend(vm_configuration=((0, ShanghaiVM),)))
        self.sender = self.vm.get_accounts()[0]
        self.counts = Counter()

    def contract(self, source, entry):
        artifact_path = self.work / "contract.json"
        cli("build", source, entry, "--target", "evm", "-o", artifact_path)
        artifact = json.loads(artifact_path.read_text())
        receipt = self.receipt({"data": artifact["bytecode"]})
        assert receipt["status"] == 1
        address = receipt["contract_address"]
        assert self.vm.get_code(address) == artifact["deployedBytecode"]
        functions = load_project(source)
        function = functions.entry_points[entry]
        program = lower_entry(functions, function)
        abi, error = artifact["abi"]
        assert error["name"] == "SatedFault" and abi["name"] == function.name.spelling
        types = [item["type"] for item in abi["inputs"]]
        signature = abi["name"] + "(" + ",".join(types) + ")"
        method = keccak(text=signature)[:4]
        assert artifact["methodIdentifiers"] == {signature: method.hex()}

        def transaction(args):
            return {"to": address, "data": "0x" + (method + encode(types, args)).hex()}

        def check(args):
            tx = transaction(args)
            call = lambda: self.vm.call({**tx, "gas": 15_000_000, "from": self.sender})
            try:
                expected = Machine(functions).invoke(function, args)
            except (Fault, Limit) as exc:
                data = reverted(call)
                assert data[:4] == ERROR_SELECTOR and len(data) == 68, (entry, args, data)
                code, site = decode(["uint8", "uint32"], data[4:])
                location = artifact["diagnostics"][site]
                reason = location["reason"]
                assert (code, location["file"], location["line"], location["column"]) == (
                    CODES[reason], exc.at.file, exc.at.line, exc.at.column), (entry, args, data)
                if isinstance(exc, Limit):
                    assert reason == "call budget"
                else:
                    assert reason in str(exc), (reason, str(exc))
                try:
                    execute(program, args)
                except type(exc) as ir_fault:
                    assert ir_fault.at == exc.at and str(ir_fault) == str(exc)
                else:
                    raise AssertionError("IR accepted a rejected input")
                self.counts["source faults"] += 1
            else:
                assert execute(program, args) == expected
                raw = bytes.fromhex(call()[2:])
                assert raw == encode([abi["outputs"][0]["type"]], [expected]), (entry, args, expected)
                self.counts["returns"] += 1
            return tx
        return artifact, receipt, transaction, check

    def receipt(self, tx):
        tx_hash = self.vm.send_transaction({**tx, "from": self.sender, "gas": 15_000_000})
        return self.vm.get_transaction_receipt(tx_hash)

    def reject_abi(self, tx):
        assert reverted(lambda: self.vm.call({**tx, "gas": 500_000, "from": self.sender})) == b""
        self.counts["ABI rejections"] += 1


def check_inventory(replay):
    source = ROOT / "examples/portable/inventory.sated"
    artifact, deployment, tx_for, check = replay.contract(source, "reserve")
    assert artifact["methodIdentifiers"] == {"reserve(uint64,uint64)": "d342ee0e"}
    amounts = (0, 1, 5, 12, MAX_INTEGER["u64"] - 1, MAX_INTEGER["u64"])
    for args in product(amounts, repeat=2):
        check(args)
    valid = tx_for((12, 5))
    data = valid["data"]
    for bad in ("0x", data[:8], data[:-2], data + "00", "0x00000000" + data[10:],
                data[:10] + (1 << 64).to_bytes(32, "big").hex() + data[74:],
                data[:74] + (1 << 255).to_bytes(32, "big").hex()):
        replay.reject_abi({**valid, "data": bad})
    replay.reject_abi({**valid, "value": 1})
    replay.reject_abi({"value": 1, "data": artifact["bytecode"]})
    gas = {}
    for args, status in [((12, 5), 1), ((5, 12), 0)]:
        receipt = replay.receipt(tx_for(args))
        assert receipt["status"] == status
        gas[str(args)] = receipt["gas_used"]
    return {"fork": artifact["evmVersion"], "compiler": artifact["solc"],
            "reserve_pairs": len(amounts) ** 2, "creation_bytes": (len(artifact["bytecode"]) - 2) // 2,
            "runtime_bytes": (len(artifact["deployedBytecode"]) - 2) // 2,
            "deployment_gas": deployment["gas_used"], "transaction_gas": gas}


def check_widths(replay, work):
    path = work / "widths.sated"
    for ty, maximum in MAX_INTEGER.items():
        path.write_text(f"""
fn math(kind:u8, a:{ty}, b:{ty})->{ty} {{
    if kind == 0 {{ a+b }} else {{ if kind == 1 {{ a-b }} else {{
    if kind == 2 {{ a*b }} else {{ if kind == 3 {{ a/b }} else {{ a%b }} }} }} }}
}}
fn narrow(a:{ty})->u8 {{a.u8}}
fn widen(a:{ty})->u128 {{a.u128}}
""")
        _, _, _, check = replay.contract(path, "math")
        for kind, a, b in product(range(5), (0, 1, maximum - 1, maximum), (0, 1, 2, maximum)):
            check((kind, a, b))
        for name in ("narrow", "widen"):
            _, _, _, check = replay.contract(path, name)
            for x in (0, 255, min(256, maximum), maximum):
                check((x,))


def check_flow(replay, work):
    (work / "helper.sated").write_text(
        "fn next(x:u64)->u64 requires x>0u64; ensures result>x; {x+1u64}")
    stress = "fn a()->u8 {0}\n" + "\n".join(
        f"fn {name}()->u8 {{" + "".join(f"let x{i}={callee}();" for i in range(8)) + "0}"
        for name, callee in zip("bcdef", "abcde"))
    path = work / "flow.sated"
    params = ", ".join(f"x{i}:u128" for i in range(16))
    path.write_text('import "helper.sated" as lib;\n' + """
fn branch(flag:bool,x:u64)->u64 { if flag {lib.next(x)} else {x} }
fn condition(flag:bool,x:u8)->bool { (!flag || x != 0) && (flag || 5 / x >= 1) }
fn ordered(a:u8,b:u8)->u8 {a}
fn first()->u8 {ordered(0-1,1/0)}
fn staged(x:u64)->u64 { (x+1u64)-1u64 }
fn eager()->u8 { let ignored = 1%0; 0 }
fn post(x:u8)->u8 ensures result<8; {x}
fn compare(a:u8,b:u8)->bool {(a<=b && b>=a) || (a>b && a!=b)}
""" + stress + "\nfn budget(take:bool)->u8 { if take {f()} else {0} }\n"
        + f"fn many({params})->u128 {{" + "+".join(f"x{i}" for i in range(16)) + "}")
    for name, vectors in {
            "branch": [(False, 0), (True, 0), (True, 1), (True, MAX_INTEGER["u64"])],
            "condition": list(product((True, False), (0, 1, 5))),
            "first": [()], "staged": [(1,), (MAX_INTEGER["u64"],)], "eager": [()],
            "post": [(7,), (8,)], "compare": [(1, 1), (2, 1), (0, 1)],
            "budget": [(False,), (True,)], "many": [tuple(range(16))]}.items():
        _, _, tx_for, check = replay.contract(path, name)
        for args in vectors:
            check(args)
        if name == "condition":
            tx = tx_for((True, 1))
            replay.reject_abi({**tx, "data": tx["data"][:10] + f"{2:064x}" + tx["data"][74:]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sbpf-runner", type=Path,
                        help="also replay the inventory corpus with the built sated_accounts LiteSVM runner")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sated-evm-check-") as folder:
        work = Path(folder)
        replay = Replay(work)
        report = check_inventory(replay)
        check_widths(replay, work)
        check_flow(replay, work)
        report["calls"] = dict(replay.counts)
        report["reservation_vouchers"] = replay_vouchers(replay.vm, work)
        if args.sbpf_runner:
            elf = work / "reserve.so"
            cli("build", ROOT / "examples/portable/inventory.sated", "reserve", "--target", "sbpf", "-o", elf)
            solana = subprocess.check_output([args.sbpf_runner.resolve(), elf, "--reserve"], text=True).strip()
            if solana != "36 checked inventory reservations":
                raise RuntimeError(f"incomplete sBPF replay: {solana}")
            report["sbpf_reserve_pairs"] = 36
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
