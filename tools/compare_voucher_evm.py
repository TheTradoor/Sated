"""Run fresh Shanghai chains with a common voucher ABI and transaction sequence."""
import json
from pathlib import Path
import subprocess
import tempfile

from check_evm import Replay, replay_vouchers

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/voucher-evm"


def solidity(via_ir):
    artifact = ["evm.bytecode.object", "evm.deployedBytecode.object"]
    settings = {"viaIR": via_ir, "evmVersion": "shanghai", "optimizer": {"enabled": True, "runs": 200},
                "metadata": {"appendCBOR": False}, "outputSelection": {"*": {"*": artifact}}}
    request = {"language": "Solidity", "sources": {"Voucher.sol": {"content": (FIXTURES / "Voucher.sol").read_text()}},
               "settings": settings}
    output = subprocess.check_output(["solc", "--standard-json"], input=json.dumps(request), text=True)
    result = json.loads(output)
    for error in result.get("errors", []):
        if error["severity"] == "error":
            raise ValueError(error["formattedMessage"])
    evm = result["contracts"]["Voucher.sol"]["Voucher"]["evm"]
    return {key: "0x"+evm[key]["object"] for key in ("bytecode", "deployedBytecode")}


def vyper():
    version = subprocess.check_output(["vyper", "--version"], text=True).strip()
    if version.split("+")[0] != "0.4.3":
        raise ValueError("expected Vyper 0.4.3")
    result = subprocess.check_output(["vyper", "--evm-version", "shanghai", "--optimize", "gas",
                                      "--no-bytecode-metadata", "-f", "bytecode,bytecode_runtime",
                                      FIXTURES / "voucher.vy"], text=True)
    return dict(zip(("bytecode", "deployedBytecode"), result.splitlines(), strict=True))


def main():
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        outputs = {}
        for name, artifact in [("Sated", None), ("Solidity", solidity(False)),
                               ("Solidity-viaIR", solidity(True)), ("Vyper", vyper())]:
            outputs[name] = replay_vouchers(Replay(work).vm, work, artifact, vyper_layout=name == "Vyper")
        print(json.dumps(outputs, indent=2))


if __name__ == "__main__":
    main()
