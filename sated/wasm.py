"""Lower portable scalar rules to checked Rust for WebAssembly and chain adapters."""
import os
from pathlib import Path
import subprocess
import tempfile

from .portable_ir import lower_entry
from .runtime import CALL_BUDGET
from .syntax import SatedError

COMPARE = {"lt": "<", "le": "<=", "gt": ">", "ge": ">=", "eq": "==", "ne": "!="}
FAULT = {"checked_add": 3, "checked_sub": 4, "checked_mul": 3, "checked_div": 5, "checked_rem": 6}


def rust_kernel(program):
    names = {name: f"rule{i}" for i, name in enumerate(program.functions)}

    def value(expr):
        op = expr.op
        if op == "constant":
            return str(expr.immediate).lower() if expr.ty == "bool" else f"{expr.immediate}{expr.ty}"
        if op == "local":
            return f"x{expr.immediate}"
        args = [value(arg) for arg in expr.operands]
        if op == "call":
            # Rust holds a mutable reference for the duration of the call. Evaluate
            # nested argument calls first, in source order, before borrowing fuel.
            bindings = " ".join(f"let a{i} = {arg};" for i, arg in enumerate(args))
            params = ", ".join(["fuel"] + [f"a{i}" for i in range(len(args))])
            return f"{{ {bindings} {names[expr.immediate]}({params})? }}"
        if op == "branch":
            return f"(if {args[0]} {{ {args[1]} }} else {{ {args[2]} }})"
        if op == "not":
            return f"(!{args[0]})"
        if op == "checked_cast":
            return f"{expr.ty}::try_from({args[0]}).map_err(|_| 3u8)?"
        if op in COMPARE:
            return f"({args[0]} {COMPARE[op]} {args[1]})"
        return f"({args[0]}).{op}({args[1]}).ok_or({FAULT[op]}u8)?"

    lines = []
    for name, fn in program.functions.items():
        params = [f"x{i}: {ty}" for i, ty in enumerate(fn.parameters)]
        lines.append("#[allow(unused_parens, unused_variables)]")
        lines.append(f"fn {names[name]}({', '.join(['fuel: &mut u32']+params)}) -> Result<{fn.returns}, u8> {{")
        lines.append("    *fuel = fuel.checked_sub(1).ok_or(7u8)?;")
        for clause in fn.requires:
            lines.append(f"    if !({value(clause)}) {{ return Err(1); }}")
        for i, expr in enumerate(fn.bindings, len(params)):
            lines.append(f"    let x{i} = {value(expr)};")
        result = f"x{len(params)+len(fn.bindings)}"
        lines.append(f"    let {result} = {value(fn.body)};")
        for clause in fn.ensures:
            lines.append(f"    if !({value(clause)}) {{ return Err(2); }}")
        lines.extend([f"    Ok({result})", "}"])
    fn = program.functions[program.entry]
    params = [f"x{i}: {ty}" for i, ty in enumerate(fn.parameters)]
    args = ", ".join(["&mut fuel"] + [f"x{i}" for i in range(len(params))])
    lines.extend([f"pub fn sated_rule({', '.join(params)}) -> Result<{fn.returns}, u8> {{",
                  f"    let mut fuel = {CALL_BUDGET};", f"    {names[program.entry]}({args})", "}"])
    return "\n".join(lines) + "\n"


def build_wasm(functions, entry, output):
    program = lower_entry(functions, entry)
    fn = program.functions[program.entry]
    if "u128" in (*fn.parameters, fn.returns):
        raise SatedError("standalone Wasm ABI supports bool and integers through u64", entry.name)
    if any(output.resolve() == path or (output.exists() and output.samefile(path)) for path in functions.sources):
        raise SatedError("choose an output different from the source file")
    args, params, checks = [], [], []
    for i, ty in enumerate(fn.parameters):
        name = f"a{i}"
        params.append(f"{name}: u64")
        if ty == "bool":
            checks.append(f"if {name} > 1 {{ core::arch::wasm32::unreachable() }}")
            args.append(f"({name} == 1)")
        else:
            args.append(f"{ty}::try_from({name}).unwrap_or_else(|_| core::arch::wasm32::unreachable())")
    wrapper = [f'#[no_mangle] pub extern "C" fn run({", ".join(params)}) -> u64 {{', *checks,
               f'sated_rule({", ".join(args)}).unwrap_or_else(|_| core::arch::wasm32::unreachable()) as u64', "}"]
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp).resolve()
        (work / "rule.rs").write_text("#![no_std]\n#[panic_handler] fn panic(_: &core::panic::PanicInfo) -> ! "
                                     "{ core::arch::wasm32::unreachable() }\n" + rust_kernel(program) + "\n".join(wrapper))
        proc = subprocess.run(["rustc", "--edition=2021", "--target=wasm32-unknown-unknown", "--crate-type=cdylib",
                               "-Copt-level=s", "-Cpanic=abort", "-Cstrip=symbols", "rule.rs", "-o", "rule.wasm"],
                              cwd=work, capture_output=True, text=True)
        if proc.returncode:
            raise SatedError(proc.stderr.strip() or "rustc failed")
        os.replace(work / "rule.wasm", output)
