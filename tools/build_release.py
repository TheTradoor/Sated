"""Build a funded two-approval release from its shared Sated policy."""

import argparse
import json
import os
from pathlib import Path
import sys
from string import Template
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sated import evm, native, sbpf
from sated.modules import load_project
from sated.portable_ir import lower_entry
from sated.runtime import CALL_BUDGET
from sated.syntax import SatedError
from tools.build_funded_move import funded_policy, package
from tools.build_voucher import abi_function, public_key

APP = ROOT / "examples/portable"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("sbpf", "evm", "aptos"), required=True)
    for field in ("first", "second", "payee", "escrow"):
        parser.add_argument("--" + field)
    parser.add_argument("--amount", type=int)
    parser.add_argument("--framework", type=Path, help="local Aptos framework checkout")
    parser.add_argument("--address", help="Aptos package publisher")
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    names = ("first", "second", "payee", "escrow")
    functions = load_project(APP / "release.sated")
    entry = functions["approve"]
    program = lower_entry(functions, entry)
    if (
        not entry.authorization_count
        or program.functions[program.entry].parameters != ("u8", "bool", "bool")
        or entry.returns != "u8"
    ):
        raise SatedError("expected approve(u8, bool, bool) -> u8 with authorization")
    if args.target == "aptos":
        if not args.framework or not args.address:
            parser.error("Aptos requires --framework and --address")
        try:
            policy, transition = funded_policy(program)
            package(args.output, args.framework, args.address, policy, transition=transition)
        except ValueError as error:
            parser.error(str(error))
        return
    inputs = [*functions.sources, APP / "release.c", APP / "release.yul", Path(__file__)]
    if any(
        args.output.resolve() == p.resolve() or (args.output.exists() and args.output.samefile(p))
        for p in inputs
    ):
        parser.error("choose a different output path from the application source")
    with TemporaryDirectory(dir=args.output.parent) as directory:
        work = Path(directory)
        if args.target == "sbpf":
            if not all(getattr(args, n) for n in names) or not (
                args.amount and 0 < args.amount < 2**64
            ):
                parser.error("sBPF requires four public keys and a positive u64 amount")
            keys = {n: public_key(getattr(args, n)) for n in names}
            if len(set(keys.values())) != 4:
                parser.error("the four addresses must be distinct")
            kernel = [
                "static __attribute__((always_inline)) inline "
                + native.Emitter(functions.types, functions[n].returns).function(functions[n])
                for n in program.functions
            ]
            adapter = Template((APP / "release.c").read_text()).substitute(
                budget=CALL_BUDGET,
                amount=args.amount,
                **{n: ", ".join(map(str, k)) for n, k in keys.items()},
            )
            sbpf.link_sbpf(
                "\n".join([sbpf.WIDE_SCALARS, sbpf.WIDE_DIVISION, sbpf.CONTEXT, *kernel, adapter]),
                Path(os.environ["SATED_PLATFORM_TOOLS"]),
                work,
            )
            artifact = work / "program.so"
        else:
            if any(getattr(args, n) is not None for n in (*names, "amount")):
                parser.error("EVM deployment uses payable constructor arguments")
            emitter = evm.Emitter(program)
            for fn in program.functions.values():
                emitter.function(fn)
            approve = abi_function("approve")
            state = abi_function("state", outputs=[("", "uint8")], view=True)
            fault = evm.interface(entry)[1]
            src = Template((APP / "release.yul").read_text()).substitute(
                approve="0x" + evm.selector(approve),
                state="0x" + evm.selector(state),
                fault="0x" + evm.selector(fault),
                transition=emitter.names[program.entry],
                kernel="\n".join(emitter.lines),
                budget=CALL_BUDGET,
            )
            init, runtime = evm.compile_yul(src)
            constructor = {
                "type": "constructor",
                "stateMutability": "payable",
                "inputs": [{"name": n, "type": "address"} for n in names[:3]],
            }
            artifact = work / "release.json"
            artifact.write_text(
                json.dumps(
                    {
                        "abi": [constructor, approve, state, fault],
                        "bytecode": init,
                        "deployedBytecode": runtime,
                        "diagnostics": emitter.sites,
                    },
                    indent=2,
                )
                + "\n"
            )
        os.replace(artifact, args.output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, SatedError) as error:
        sys.exit(str(error))
