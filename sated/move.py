"""Emit a checked Move function for bounded policies with sparse admission."""
from .finite import boolean_arms, sparse_cases, two_flag_set
from .syntax import SatedError


def move_kernel(program):
    fn = program.functions[program.entry]
    cases = sparse_cases(program)
    if cases is None:
        raise SatedError("Move emission requires a sparse single-function u8/bool policy", fn.name)

    def condition(row, skip=None):
        terms = []
        for i, (ty, value) in enumerate(zip(fn.parameters, row, strict=True)):
            if i == skip or value is None:
                continue
            if ty == "bool":
                terms.append(f"x{i}" if value else f"!x{i}")
            else:
                terms.append(f"x{i} == {value}")
        return " && ".join(terms) or "true"

    params = ", ".join(f"x{i}: {ty}" for i, ty in enumerate(fn.parameters))
    lines = [f"fun sated_rule({params}): {fn.returns} {{"]
    flags = two_flag_set(cases, fn.parameters, fn.returns)
    if flags is not None:
        state, first, second = flags
        lines[0] = "inline " + lines[0]
        lines.extend([f"    assert!(x{first} != x{second}, 1);",
                      f"    let role = if (x{first}) {{ 1u8 }} else {{ 2u8 }};",
                      f"    assert!((x{state} & (252 | role)) == 0, 1);",
                      f"    x{state} | role", "}", ""])
        return "\n".join(lines)
    arms = boolean_arms(cases, fn.parameters)
    if arms is not None:
        i, yes, no = arms
        lines.append(f"    if (x{i}) {{")
        for row, ending in ((yes, "    } else {"), (no, "    }")):
            lines.extend([f"        assert!({condition(row, i)}, 1);",
                          f"        {str(cases[row]).lower()}", ending])
        return "\n".join([*lines, "}", ""])
    for row, result in cases.items():
        lines.append(f"    if ({condition(row)}) {{ return {str(result).lower()} }};")
    return "\n".join([*lines, "    abort 1", "}", ""])
