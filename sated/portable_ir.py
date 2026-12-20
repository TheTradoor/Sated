"""Lower checked scalar functions to a target-independent, structured value IR."""
from dataclasses import dataclass
import operator

from .runtime import CALL_BUDGET, Fault, Limit, PostconditionFault, display
from .syntax import MAX_INTEGER, SCALARS, SatedError, Token


@dataclass(frozen=True)
class Value:
    op: str
    ty: str
    at: Token
    operands: tuple["Value", ...] = ()
    # Constants carry their value, locals a slot, and calls a resolved symbol.
    immediate: int | bool | str | None = None


@dataclass(frozen=True)
class Function:
    name: Token
    parameters: tuple[str, ...]
    returns: str
    requires: tuple[Value, ...]
    bindings: tuple[Value, ...]
    body: Value
    ensures: tuple[Value, ...]


@dataclass(frozen=True)
class Program:
    entry: str
    functions: dict[str, Function]


BINARY = {
    "+": "checked_add", "-": "checked_sub", "*": "checked_mul",
    "/": "checked_div", "%": "checked_rem",
    "==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge",
}


def small_function(fn, limit):
    """Bound the IR work considered by optional leaf specializations."""
    pending = [*fn.requires, *fn.bindings, fn.body, *fn.ensures]
    while pending and limit > 0:
        pending.extend(pending.pop().operands)
        limit -= 1
    return not pending


def scalar_type(ty, at):
    if ty not in SCALARS:
        raise SatedError(f"portable IR does not support type {ty}", at)
    return ty


def lower_entry(functions, entry):
    """Lower only the selected entry and its statically reachable callees."""
    lowered = {}

    def lower_function(fn):
        if fn.name.text in lowered:
            return
        parameters = tuple(scalar_type(ty, token) for token, ty in fn.params)
        scalar_type(fn.returns, fn.name)
        slots = {token.text: index for index, (token, _) in enumerate(fn.params)}

        def lower(expr):
            at = expr.at
            ty = scalar_type(expr.ty, at)
            if expr.kind == "literal":
                value = at.text == "true" if ty == "bool" else int(at.text.partition("u")[0])
                return Value("constant", ty, at, immediate=value)
            if expr.kind == "name":
                return Value("local", ty, at, immediate=slots[at.text])
            if expr.kind == "call":
                lower_function(functions[at.text])
                return Value("call", ty, at, tuple(map(lower, expr.children)), at.text)
            if expr.kind == "binary" and at.text in ("&&", "||"):
                left, right = map(lower, expr.children)
                short = Value("constant", "bool", at, immediate=at.text == "||")
                arms = (right, short) if at.text == "&&" else (short, right)
                return Value("branch", ty, at, (left, *arms))
            if expr.kind == "binary":
                op = BINARY[at.text]
            elif expr.kind == "unary":
                op = "not"
            elif expr.kind == "cast":
                op = "checked_cast"
            elif expr.kind == "if":
                op = "branch"
            else:
                raise SatedError(f"portable IR does not support {expr.kind}", at)
            return Value(op, ty, at, tuple(map(lower, expr.children)))

        requires = tuple(map(lower, fn.requires))
        bindings = []
        for token, expr in fn.locals:
            bindings.append(lower(expr))
            slots[token.text] = len(slots)
        body = lower(fn.body)
        slots["result"] = len(slots)
        lowered[fn.name.text] = Function(fn.name, parameters, fn.returns, requires,
                                         tuple(bindings), body, tuple(map(lower, fn.ensures)))

    lower_function(entry)
    return Program(entry.name.text, lowered)


ARITHMETIC = {
    "checked_add": operator.add, "checked_sub": operator.sub, "checked_mul": operator.mul,
    "checked_div": operator.floordiv, "checked_rem": operator.mod,
}
COMPARISONS = {
    "eq": operator.eq, "ne": operator.ne, "lt": operator.lt,
    "le": operator.le, "gt": operator.gt, "ge": operator.ge,
}


class AdmissionFault(Fault):
    """A false precondition in the portable interpreter."""


def execute(program, arguments):
    """Execute lowered values independently of the source interpreter."""
    entry = program.functions[program.entry]
    if len(arguments) != len(entry.parameters):
        raise SatedError(f"'{program.entry}' expects {len(entry.parameters)} arguments", entry.name)
    for value, ty in zip(arguments, entry.parameters):
        if ty == "bool":
            valid = type(value) is bool
        else:
            valid = type(value) is int and 0 <= value <= MAX_INTEGER[ty]
        if not valid:
            raise SatedError(f"expected a {ty} value", entry.name)
    remaining = CALL_BUDGET

    def invoke(fn, slots):
        nonlocal remaining
        if remaining == 0:
            raise Limit("function-call budget exhausted", fn.name)
        remaining -= 1

        def evaluate(expr):
            op = expr.op
            if op == "constant":
                return expr.immediate
            if op == "local":
                return slots[expr.immediate]
            if op == "call":
                return invoke(program.functions[expr.immediate], list(map(evaluate, expr.operands)))
            left = evaluate(expr.operands[0])
            if op == "branch":
                return evaluate(expr.operands[1 if left else 2])
            if op == "not":
                return not left
            if op == "checked_cast":
                result = left
            else:
                right = evaluate(expr.operands[1])
                if op in COMPARISONS:
                    return COMPARISONS[op](left, right)
                if right == 0 and op in ("checked_div", "checked_rem"):
                    reason = "division" if op == "checked_div" else "remainder"
                    raise Fault(f"{reason} by zero", expr.at)
                result = ARITHMETIC[op](left, right)
            if result < 0:
                raise Fault(f"{expr.ty} underflow", expr.at)
            if result > MAX_INTEGER[expr.ty]:
                raise Fault(f"{expr.ty} overflow", expr.at)
            return result

        for clause in fn.requires:
            if not evaluate(clause):
                raise AdmissionFault(f"precondition failed in {fn.name.spelling}", clause.at)
        for binding in fn.bindings:
            slots.append(evaluate(binding))
        result = evaluate(fn.body)
        slots.append(result)
        for clause in fn.ensures:
            if not evaluate(clause):
                raise PostconditionFault(f"postcondition failed in {fn.name.spelling} (result={display(result)})",
                                         clause.at, result=result)
        return result

    return invoke(entry, list(arguments))
