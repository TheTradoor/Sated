"""Exhaustive specialization of small, sparse scalar policies."""
from itertools import product

from .portable_ir import AdmissionFault, execute, small_function
from .runtime import Fault


def sparse_cases(program):
    """Compile sparse small policies by evaluating every typed input, including checks."""
    fn = program.functions[program.entry]
    types = fn.parameters
    if (len(program.functions) != 1 or len(types) > 4 or types.count("u8") != 1
            or any(t not in ("u8", "bool") for t in types) or not fn.requires or not small_function(fn, 96)):
        return None
    domains = [range(256) if ty == "u8" else (False, True) for ty in types]
    cases = {}
    for args in product(*domains):
        try:
            cases[args] = execute(program, list(args))
        except AdmissionFault:
            continue
        except Fault:
            return None  # Preserve the original diagnostic for other failure modes.
        if len(cases) > 16:
            return None
    if not cases:
        return None
    # Merge pairs that exhaust a Boolean dimension with identical outputs.
    for i, ty in enumerate(types):
        if ty == "bool":
            for row in list(cases):
                if row in cases and row[i] is False:
                    other = row[:i] + (True,) + row[i+1:]
                    if other in cases and cases[row] == cases[other]:
                        value = cases.pop(row)
                        del cases[other]
                        cases[row[:i] + (None,) + row[i+1:]] = value
    return cases


def boolean_arms(cases, types, excluded=()):
    """Return the selector and its true/false rows for a disjoint two-arm policy."""
    if len(cases) == 2:
        a, b = cases
        for i, ty in enumerate(types):
            if i not in excluded and ty == "bool" and {a[i], b[i]} == {True, False}:
                return (i, a, b) if a[i] else (i, b, a)
    return None


def two_flag_set(cases, types, returns):
    """Identify the entire admission table for inserting either of two flags once."""
    if returns != "u8" or sorted(types) != ["bool", "bool", "u8"] or len(cases) != 4:
        return None
    state = types.index("u8")
    roles = [i for i, ty in enumerate(types) if ty == "bool"]
    expected = {(0, True, False): 1, (0, False, True): 2, (1, False, True): 3, (2, True, False): 3}
    for first, second in (roles, roles[::-1]):
        by_role = {(row[state], row[first], row[second]): result for row, result in cases.items()}
        if by_role == expected:
            return state, first, second
    return None
