"""Build the same Sated reservation policy with an Ethereum or Solana state adapter."""
import argparse
import json
import os
from pathlib import Path
from string import Template
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sated import evm, native, sbpf
from sated.modules import load_project
from sated.portable_ir import AdmissionFault, execute, lower_entry, small_function
from sated.runtime import CALL_BUDGET, Fault, Limit
from sated.syntax import SatedError

APP = ROOT / "examples/portable"
SOURCE = APP / "voucher.sated"
BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def public_key(text):
    if not text or len(text) > 44 or any(c not in BASE58 for c in text):
        raise SatedError("expected the issuer's base58 Solana public key")
    value = 0
    for c in text:
        value = value * 58 + BASE58.index(c)
    padding = len(text) - len(text.lstrip("1"))
    raw = bytes(padding) + value.to_bytes((value.bit_length() + 7) // 8, "big")
    if len(raw) != 32 or not any(raw):
        raise SatedError("issuer must be a nonzero 32-byte Solana public key")
    return raw


def abi_function(name, inputs=(), outputs=(), view=False):
    def fields(items):
        return [{"name": n, "type": t} for n, t in items]
    return {"name": name, "type": "function", "stateMutability": "view" if view else "nonpayable",
            "inputs": fields(inputs), "outputs": fields(outputs)}


def issue_preflight(program, entry, sites):
    # The EVM adapter passes a false holder flag for issue. An authorization
    # failure can precede the storage read only if every possible stored u8
    # state yields that same source fault. Keep the normal path otherwise.
    if len(program.functions) != 1 or len(entry.requires) != 1 or not small_function(program.functions[program.entry], 96):
        return ""
    token = entry.requires[0].at
    for state in range(256):
        try:
            execute(program, [state, True, False, False])
        except AdmissionFault as error:
            if error.at == token:
                continue
        except (Fault, Limit):
            pass
        return ""
    for site, info in enumerate(sites):
        if (info["function"], info["file"], info["line"], info["column"], info["reason"]) == (
                entry.name.text, token.file, token.line, token.column, "precondition"):
            return f"if iszero(authorized) {{ fail(1, {site}) }}"
    return ""


def build_ethereum(program, entry, template, destination):
    emitter = evm.Emitter(program)
    for fn in program.functions.values():
        emitter.function(fn)
    id_arg = ("id", "bytes32")
    holder = ("holder", "address")
    methods = [abi_function("issue", [id_arg, holder]), abi_function("redeem", [id_arg]),
               abi_function("voucher", [id_arg], [holder, ("state", "uint8")], view=True),
               abi_function("issuer", outputs=[("", "address")], view=True)]
    fault = evm.interface(entry)[1]
    selectors = {item["name"]: "0x" + evm.selector(item) for item in methods}
    yul = template.substitute(**selectors, transition=emitter.names[program.entry],
                              kernel="\n".join(emitter.lines), fault="0x" + evm.selector(fault),
                              budget=CALL_BUDGET, issue_preflight=issue_preflight(program, entry, emitter.sites))
    init, runtime = evm.compile_yul(yul)
    artifact = {"abi": [*methods, fault], "bytecode": init, "deployedBytecode": runtime,
                "diagnostics": emitter.sites, "solc": evm.SOLC, "evmVersion": evm.FORK}
    destination.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=("evm", "sbpf"))
    parser.add_argument("--issuer", help="Solana issuer public key, bound into the executable")
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    if (args.target == "sbpf") != (args.issuer is not None):
        parser.error("--issuer is required for sBPF; on Ethereum the creating account is the issuer")
    functions = load_project(SOURCE)
    entry = functions["transition"]
    if not entry.authorization_count:
        raise SatedError("stateful voucher transition requires an explicit authorizes clause", entry.name)
    program = lower_entry(functions, entry)
    if program.functions[program.entry].parameters != ("u8", "bool", "bool", "bool") or entry.returns != "u8":
        raise SatedError("the voucher adapter expects transition(u8, bool, bool, bool) -> u8", entry.name)
    adapter = APP / ("voucher.yul" if args.target == "evm" else "voucher.c")
    for path in (*functions.sources, APP / "voucher.yul", APP / "voucher.c", Path(__file__).resolve()):
        if args.output.resolve() == path or (args.output.exists() and args.output.samefile(path)):
            raise SatedError("choose an output different from the application source")
    template = Template(adapter.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix=".sated-voucher-", dir=args.output.parent) as temp:
        work = Path(temp)
        if args.target == "evm":
            artifact = work / "voucher.json"
            build_ethereum(program, entry, template, artifact)
        else:
            key = public_key(args.issuer)
            kernels = ["static __attribute__((always_inline)) inline " + native.Emitter(functions.types, functions[name].returns).function(functions[name])
                       for name in program.functions]
            adapter_c = template.substitute(issuer=", ".join(map(str, key)), budget=CALL_BUDGET)
            source = "\n".join([sbpf.WIDE_SCALARS, sbpf.WIDE_DIVISION, sbpf.CONTEXT, *kernels, adapter_c])
            platform = Path(os.environ.get("SATED_PLATFORM_TOOLS", "")).resolve()
            sbpf.link_sbpf(source, platform, work)
            artifact = work / "program.so"
        os.replace(artifact, args.output)
    print(f"Built {args.output}")


if __name__ == "__main__":
    try:
        main()
    except (SatedError, OSError) as error:
        sys.exit(str(error))
