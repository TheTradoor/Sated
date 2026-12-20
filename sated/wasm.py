"""Lower portable scalar rules to checked Rust for WebAssembly and chain adapters."""
import os
from pathlib import Path
import subprocess
import tempfile

from .finite import boolean_arms, sparse_cases, two_flag_set
from .portable_ir import lower_entry
from .runtime import CALL_BUDGET
from .syntax import SatedError

COMPARE = {"lt": "<", "le": "<=", "gt": ">", "ge": ">=", "eq": "==", "ne": "!="}
FAULT = {"checked_add": 3, "checked_sub": 4, "checked_mul": 3, "checked_div": 5, "checked_rem": 6}


def two_arm_policy(cases, types, returns):
    """Factor a pair of disjoint rows around their opposite Boolean selector."""
    arms = boolean_arms(cases, types)
    if arms is None:
        return None
    index, yes, no = arms
    state = types.index("u8")
    selector = f"x{index}"

    def select(a, b, ty):
        if a == b:
            return str(a).lower()
        if ty != "bool" and abs(a - b) == 1:
            flag = selector if a > b else "!" + selector
            offset = f"{min(a, b)} + " if min(a, b) else ""
            return f"{offset}{ty}::from({flag})"
        return f"if {selector} {{ {str(a).lower()} }} else {{ {str(b).lower()} }}"

    def guard(row):
        terms = [("" if val else "!") + f"x{i}" for i, val in enumerate(row)
                 if i not in (index, state) and val is not None]
        return " && ".join(terms) or "true"

    allowed = f"if {selector} {{ {guard(yes)} }} else {{ {guard(no)} }}"
    if (returns == "u8" and (yes[state] ^ no[state]) == 1
            and all(cases[row] == row[state] + 1 for row in (yes, no))):
        # The selector flips precisely the low bit between the two admitted states.
        # Both admitted successors were evaluated in u8, so increment cannot wrap.
        same_state = f"(x{state} ^ u8::from({selector})) == {no[state]}"
        return (f"    if ({same_state}) && ({allowed}) {{ Ok(x{state}.wrapping_add(1)) }} "
                "else { Err(1) }")
    result = select(cases[yes], cases[no], returns)
    expected = select(yes[state], no[state], "u8")
    # Authorize first so an adapter that resolves the action-specific role
    # once can discard the inactive role before testing the stored state.
    return f"    if !(({allowed}) && (x{state} == ({expected}))) {{ return Err(1); }}\n    Ok({result})"


def finite_policy(program):
    cases = sparse_cases(program)
    if cases is None:
        return None
    fn = program.functions[program.entry]
    types = fn.parameters
    params = ", ".join(f"x{i}: {ty}" for i, ty in enumerate(types))
    args = ", ".join(f"x{i}" for i in range(len(types)))
    signature = f"pub fn sated_rule({params}) -> Result<{fn.returns}, u8> {{"
    flags = two_flag_set(cases, types, fn.returns)
    if flags is not None:
        state, first, second = flags
        # Only the opposite low bit may already be present. Reject all other bits at once.
        return "\n".join([signature, f"    let role = if x{first} {{ 1 }} else {{ 2 }};",
                          f"    if x{state} & (252 | role) != 0 || x{first} == x{second} {{ return Err(1); }}",
                          f"    Ok(x{state} | role)", "}", ""])
    paired = two_arm_policy(cases, types, fn.returns)
    if paired:
        return "\n".join([signature, paired, "}", ""])
    lines = [signature, f"    match ({args},) {{"]
    for row, result in cases.items():
        pattern = ", ".join("_" if v is None else str(v).lower() for v in row)
        lines.append(f"        ({pattern},) => Ok({str(result).lower()}),")
    lines += ["        _ => Err(1),", "    }", "}"]
    return "\n".join(lines) + "\n"


def rust_kernel(program):
    small = finite_policy(program)
    if small is not None:
        return small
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


def deferred_kernel(program, deferred):
    """Evaluate one of two admissible state/selector arms before reading host booleans."""
    fn = program.functions[program.entry]
    cases = sparse_cases(program)
    if not cases or len(cases) != 2 or any(fn.parameters[i] != "bool" for i in deferred):
        raise SatedError("deferred reads require a sparse two-arm policy and Boolean parameters", fn.name)
    state = fn.parameters.index("u8")
    arms = boolean_arms(cases, fn.parameters, deferred)
    if arms is None:
        raise SatedError("deferred reads require an eager Boolean action selector", fn.name)
    selector, yes, no = arms
    flag = f"x{selector}"
    if {yes[state], no[state]} == {0, 1}:
        bit = flag if yes[state] == 1 else "!" + flag
        state_check = f"x{state} == u8::from({bit})"
    elif (yes[state] ^ no[state]) == 1:
        state_check = f"(x{state} ^ u8::from({flag})) == {no[state]}"
    else:
        state_check = f"x{state} == (if {flag} {{ {yes[state]} }} else {{ {no[state]} }})"

    def guard(row):
        terms = []
        for i, value in enumerate(row):
            if i in (state, selector) or value is None:
                continue
            term = f"x{i}()?" if i in deferred else f"x{i}"
            terms.append(term if value else "!" + term)
        return " && ".join(terms) or "true"

    if fn.returns == "u8" and all(cases[row] == row[state] + 1 for row in (yes, no)):
        result = f"x{state}.wrapping_add(1)"
    else:
        result = f"if {flag} {{ {str(cases[yes]).lower()} }} else {{ {str(cases[no]).lower()} }}"
    params = ", ".join(f"x{i}: " + ("impl FnOnce() -> Result<bool, E>" if i in deferred else ty)
                       for i, ty in enumerate(fn.parameters))
    return (f"pub fn sated_rule<E>({params}) -> Result<Option<{fn.returns}>, E> {{\n"
            f"    if !({state_check}) {{ return Ok(None); }}\n"
            f"    if if {flag} {{ {guard(yes)} }} else {{ {guard(no)} }} {{ Ok(Some({result})) }} "
            "else { Ok(None) }\n}\n")
