"""Lower the portable scalar IR to strict Yul with a static Ethereum ABI."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .portable_ir import lower_entry, small_function
from .runtime import CALL_BUDGET
from .syntax import MAX_INTEGER, SatedError

SOLC = "0.8.28+commit.7893614a"
FORK = "shanghai"
FAULTS = {"precondition": 1, "postcondition": 2, "overflow": 3, "underflow": 4,
          "division by zero": 5, "remainder by zero": 6, "call budget": 7}
OPS = {"eq": "eq", "lt": "lt", "gt": "gt", "checked_add": "add", "checked_sub": "sub",
       "checked_mul": "mul", "checked_div": "div", "checked_rem": "mod"}
NEGATED = {"ne": "eq", "le": "gt", "ge": "lt"}


def abi_type(ty):
    return "bool" if ty == "bool" else "uint" + ty[1:]


def interface(entry):
    fn = {"type": "function", "name": entry.name.spelling, "stateMutability": "pure",
          "inputs": [{"name": token.text, "type": abi_type(ty)} for token, ty in entry.params],
          "outputs": [{"name": "", "type": abi_type(entry.returns)}]}
    fault = {"type": "error", "name": "SatedFault",
             "inputs": [{"name": "code", "type": "uint8"}, {"name": "site", "type": "uint32"}]}
    return [fn, fault]


def signature(item):
    return item["name"] + "(" + ",".join(arg["type"] for arg in item["inputs"]) + ")"


def selector(item):
    try:
        from Crypto.Hash import keccak
    except ImportError:
        raise SatedError("EVM builds need pycryptodome; install 'sated[evm]'") from None
    return keccak.new(digest_bits=256, data=signature(item).encode("ascii")).hexdigest()[:8]


class Emitter:
    def __init__(self, program):
        self.names = {name: f"f{i}" for i, name in enumerate(program.functions)}
        self.lines = []
        self.sites = []
        self.indent = 0
        self.serial = 0
        self.metered = len(program.functions) > 1

    def line(self, text):
        self.lines.append("    " * self.indent + text)

    def guard(self, condition, kind, at):
        site = len(self.sites)
        self.sites.append({"function": self.function_name, "file": at.file, "line": at.line,
                           "column": at.column, "reason": kind})
        if condition is not None:
            self.line(f"if {condition} {{ fail({FAULTS[kind]}, {site}) }}")

    def value(self, expr, slots):
        op = expr.op
        if op == "local":
            return slots[expr.immediate]
        if op == "constant":
            return str(int(expr.immediate))
        var = f"v{self.serial}"
        self.serial += 1
        if op == "branch":
            test, yes, no = expr.operands
            cond = self.value(test, slots)
            self.line(f"let {var}")
            self.line(f"switch {cond}")
            for label, arm in (("case 0", no), ("default", yes)):
                self.line(label + " {")
                self.indent += 1
                result = self.value(arm, slots)
                self.line(f"{var} := {result}")
                self.indent -= 1
                self.line("}")
            return var

        # Materialize effectful operands in source order before emitting a Yul call.
        args = [self.value(arg, slots) for arg in expr.operands]
        if op == "checked_cast":
            value, = args
            if MAX_INTEGER[expr.ty] < MAX_INTEGER[expr.operands[0].ty]:
                self.guard(f"gt({value}, {hex(MAX_INTEGER[expr.ty])})", "overflow", expr.at)
            return value
        if op == "call":
            term = f"{self.names[expr.immediate]}({', '.join(args)})"
        elif op == "not":
            term = f"iszero({args[0]})"
        elif op in NEGATED:
            term = f"iszero({NEGATED[op]}({', '.join(args)}))"
        else:
            left, right = args
            if op == "checked_sub":
                check = None if (left, right) in self.ordered else f"lt({left}, {right})"
                self.guard(check, "underflow", expr.at)
                self.differences[var] = (left, right, expr.ty)
            elif op == "checked_add":
                for difference, addend in ((left, right), (right, left)):
                    terms = self.differences.get(difference)
                    if terms and terms[1:] == (addend, expr.ty):
                        # Checked subtraction established a >= b, so (a-b)+b = a fits.
                        self.guard(None, "overflow", expr.at)
                        return terms[0]
            elif op in ("checked_div", "checked_rem"):
                reason = "division by zero" if op == "checked_div" else "remainder by zero"
                self.guard(f"iszero({right})", reason, expr.at)
            term = f"{OPS[op]}({left}, {right})"
        self.line(f"let {var} := {term}")
        if op in ("checked_add", "checked_mul"):
            # Operands are at most 128 bits, so the full sum/product fits the EVM word.
            self.guard(f"gt({var}, {hex(MAX_INTEGER[expr.ty])})", "overflow", expr.at)
        return var

    def function(self, fn):
        self.function_name = fn.name.text
        self.serial = 0
        self.ordered = set()
        self.differences = {}
        slots = [f"p{i}" for i in range(len(fn.parameters))]
        name = self.names[fn.name.text]
        self.line(f"function {name}({', '.join(slots)}) -> result {{")
        self.indent += 1
        self.guard("iszero(mload(96))" if self.metered else None, "call budget", fn.name)
        if self.metered:
            self.line("mstore(96, sub(mload(96), 1))")
        for clause in fn.requires:
            self.guard(f"iszero({self.value(clause, slots)})", "precondition", clause.at)
            if clause.op in ("le", "ge") and all(v.op == "local" for v in clause.operands):
                a, b = (slots[v.immediate] for v in clause.operands)
                self.ordered.add((b, a) if clause.op == "le" else (a, b))
        for binding in fn.bindings:
            slots.append(self.value(binding, slots))
        body = self.value(fn.body, slots)
        self.line(f"result := {body}")
        slots.append(body)
        for clause in fn.ensures:
            self.guard(f"iszero({self.value(clause, slots)})", "postcondition", clause.at)
        self.indent -= 1
        self.line("}")


def emit_yul(program, abi):
    fn = program.functions[program.entry]
    method = selector(abi[0])
    emitter = Emitter(program)
    emitter.lines.extend([
        'object "Sated" {', '  code {', '    if callvalue() { revert(0, 0) }',
        '    datacopy(0, dataoffset("Runtime"), datasize("Runtime"))',
        '    return(0, datasize("Runtime"))', '  }', '  object "Runtime" {', '    code {'])
    emitter.indent = 2
    invalid = f"or(callvalue(), xor(calldatasize(), {4 + 32 * len(fn.parameters)}))"
    invalid = f"or({invalid}, xor(shr(224, calldataload(0)), 0x{method}))"
    args = []
    widths = {}
    for i, ty in enumerate(fn.parameters):
        name = f"a{i}"
        emitter.line(f"let {name} := calldataload({4 + 32 * i})")
        bits = 1 if ty == "bool" else int(ty[1:])
        widths.setdefault(bits, []).append(name)
        args.append(name)
    for bits, names in widths.items():
        values = names[0]
        for name in names[1:]:
            values = f"or({values}, {name})"
        invalid = f"or({invalid}, shr({bits}, {values}))"
    emitter.line(f"if {invalid} {{ revert(0, 0) }}")
    # Small leaves have no internal calls, fuel spill or deep argument stack.
    small_leaf = not emitter.metered and len(args) <= 2 and not fn.bindings and small_function(fn, 16)
    out = "0" if small_leaf else "memoryguard(128)"
    emitter.line(f"let out := {out}")
    if emitter.metered:
        emitter.line(f"mstore(96, {CALL_BUDGET})")
    emitter.line(f"mstore(out, {emitter.names[program.entry]}({', '.join(args)}))")
    emitter.line("return(out, 32)")
    emitter.line("function fail(code, site) {")
    emitter.indent += 1
    emitter.line(f"mstore(0, shl(224, 0x{selector(abi[1])}))")
    emitter.line("mstore(4, code)")
    emitter.line("mstore(36, site)")
    emitter.line("revert(0, 68)")
    emitter.indent -= 1
    emitter.line("}")
    for function in program.functions.values():
        emitter.function(function)
    emitter.lines.extend(["    }", "  }", "}"])
    return "\n".join(emitter.lines) + "\n", emitter.sites, method


def compile_yul(source):
    compiler = shutil.which("solc")
    if not compiler:
        raise SatedError(f"EVM builds need solc {SOLC} on PATH")
    version = subprocess.run([compiler, "--version"], capture_output=True, text=True)
    if version.returncode or not re.search(r"^Version: " + re.escape(SOLC) + r"(?:\.|$)", version.stdout, re.M):
        raise SatedError(f"EVM builds need solc {SOLC} on PATH")
    request = {"language": "Yul", "sources": {"entry.yul": {"content": source}},
               "settings": {"evmVersion": FORK, "optimizer": {"enabled": True, "runs": 200},
                            "outputSelection": {"*": {"*": ["evm.bytecode.object", "evm.deployedBytecode.object"]}}}}
    proc = subprocess.run([compiler, "--standard-json"], input=json.dumps(request),
                          capture_output=True, text=True)
    if proc.returncode:
        raise SatedError(f"solc failed: {proc.stderr.strip()}")
    try:
        output = json.loads(proc.stdout)
        errors = [err["formattedMessage"] for err in output.get("errors", []) if err["severity"] == "error"]
        if errors:
            raise SatedError("\n".join(errors))
        binary = output["contracts"]["entry.yul"]["Sated"]["evm"]
        init = bytes.fromhex(binary["bytecode"]["object"])
        runtime = bytes.fromhex(binary["deployedBytecode"]["object"])
    except (KeyError, ValueError, TypeError) as exc:
        raise SatedError(f"invalid solc output: {exc}") from None
    if not init or not runtime or len(init) > 49152 or len(runtime) > 24576:
        raise SatedError("invalid EVM bytecode size for Shanghai deployment")
    return "0x" + init.hex(), "0x" + runtime.hex()


def build_evm(functions, entry, output):
    if any(output.resolve() == path or (output.exists() and output.samefile(path))
           for path in functions.sources):
        raise SatedError("choose an output different from the source file")
    program = lower_entry(functions, entry)
    abi = interface(entry)
    source, sites, method = emit_yul(program, abi)
    init, runtime = compile_yul(source)
    artifact = {"abi": abi, "bytecode": init, "deployedBytecode": runtime,
                "methodIdentifiers": {signature(abi[0]): method}, "solc": SOLC, "evmVersion": FORK,
                "diagnostics": sites}
    with tempfile.TemporaryDirectory(prefix=".sated-evm-", dir=output.parent) as folder:
        stage = Path(folder) / "artifact.json"
        stage.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
        os.replace(stage, output)
