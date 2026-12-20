"""Score specialized Yul and Huff implementations under the inventory ABI."""
import json
import subprocess
import tempfile
from itertools import product
from pathlib import Path

from check_evm import ROOT, Replay, check_inventory, reverted
from sated.evm import compile_yul


def measure(work, bytecode):
    runner = Replay(work)
    deployment = runner.receipt({"data": bytecode})
    assert deployment["status"] == 1
    address = deployment["contract_address"]
    call = lambda tx: runner.vm.call({"from": runner.sender, "gas": 500000, **tx})
    def tx(a, b):
        return {"to": address, "data": f"0xd342ee0e{a:064x}{b:064x}"}

    maximum = 2**64-1
    for a, b in product((0, 1, 5, 12, maximum-1, maximum), repeat=2):
        if a >= b:
            assert call(tx(a,b)) == f"0x{a-b:064x}"
        else:
            assert reverted(lambda: call(tx(a,b))) == bytes.fromhex("2283b3b2"+f"{1:064x}"*2)
    valid = tx(12, 5)
    data = valid["data"]
    for bad in ("0x", data[:8], data[:-2], data+"00", "0x00000000"+data[10:],
                tx(2**64, 0)["data"], tx(0,2**255)["data"]):
        runner.reject_abi({**valid, "data":bad})
    runner.reject_abi({**valid, "value":1})
    runner.reject_abi({"data":bytecode, "value":1})
    return {"runtime_bytes": (len(runner.vm.get_code(address))-2)//2, "deployment_gas":deployment["gas_used"],
            "transaction_gas":{str(args):runner.receipt(tx(*args))["gas_used"] for args in [(12,5),(5,12)]}}


if __name__ == "__main__":
    fixture = ROOT / "tests/reserve-evm"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        huff = subprocess.check_output(["huffc", "reserve.huff", "--bytecode"], text=True, cwd=fixture).strip()
        yul, _ = compile_yul((fixture / "reserve.yul").read_text())
        print(json.dumps({"Sated":check_inventory(Replay(work)), "Yul":measure(work,yul),
                          "Huff":measure(work,"0x"+huff.removeprefix("0x"))}, indent=2))
