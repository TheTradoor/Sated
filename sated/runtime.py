"""Reference execution and exhaustive checking of admitted input tuples."""
from itertools import product
import json
from math import prod
from .syntax import SatedError, MAX_INTEGER, element_type

CALL_BUDGET = 4096
DEFAULT_MAX_CASES = 65536
DOMAINS = {"u8": range(256), "bool": (False, True), "u16": range(65536)}


class Fault(SatedError):
    """The evaluated program raised a language-level fault."""


class PostconditionFault(Fault):
    """Preserve the returned value for tools that explain a failed contract."""

    def __init__(self, message, at=None, *, result=None):
        super().__init__(message, at)
        self.result = result


class Limit(SatedError):
    """A resource limit prevented a complete result."""


class Excluded(Exception):
    """An entry precondition evaluated to false during verification."""


def display(value):
    if isinstance(value, (dict, str)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, tuple):
        return "[" + ",".join(map(display, value)) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class Machine:
    def __init__(self, functions):
        self.functions = functions
        self.remaining = CALL_BUDGET

    def evaluate(self, expr, env):
        op = expr.at.text
        if expr.kind == "text":
            return expr.bindings[0]
        if expr.kind == "record":
            fields = self.functions.types[expr.ty].fields
            return {key: self.evaluate(child, env) for key, child in zip(fields, expr.children)}
        if expr.kind == "variant":
            return {op: self.evaluate(expr.children[0], env)}
        if expr.kind == "literal":
            if op in ("true", "false"):
                return op == "true"
            return int(op.partition("u")[0])
        if expr.kind == "name":
            return env[op]
        if expr.kind == "call":
            args = [self.evaluate(arg, env) for arg in expr.children]
            return self.invoke(self.functions[op], args)
        if expr.kind == "fold":
            count, initial, step = expr.children
            index, accumulator = expr.bindings
            iterations = self.evaluate(count, env)
            result = self.evaluate(initial, env)
            scope = env.copy()
            for i in range(iterations):
                if self.remaining == 0:
                    raise Limit("execution budget exhausted at fold", expr.at)
                self.remaining -= 1
                scope[index.text] = i
                scope[accumulator.text] = result
                result = self.evaluate(step, scope)
            return result
        if expr.kind == "list":
            return tuple(self.evaluate(item, env) for item in expr.children)
        a = self.evaluate(expr.children[0], env)
        if expr.kind in ("field", "payload"):
            if op not in a:
                raise Fault(f"inactive variant alternative {op}", expr.at)
            return a[op]
        if expr.kind == "tag_test":
            return op[3:] in a
        if expr.kind == "text_property":
            if op == "length":
                return len(a)
            if op == "byte_length":
                return len(a.encode("utf-8"))
            valid = (0 < len(a) <= 5 and a.isascii() and a.isdecimal()
                     and (a == "0" or a[0] != "0") and int(a) <= 65535)
            if op == "fits_u16":
                return valid
            if not valid:
                raise Fault("text is not a canonical u16", expr.at)
            return int(a)
        if expr.kind == "method":
            separator = self.evaluate(expr.children[1], env)
            if len(separator) != 1:
                raise Fault("delimiter must be one Unicode scalar", expr.at)
            before, found, after = a.partition(separator)
            if op == "contains":
                return bool(found)
            return before if op == "before" else after
        if expr.kind == "cast":
            if a > MAX_INTEGER[op]:
                raise Fault(f"{op} overflow", expr.at)
            return a
        if expr.kind == "length":
            return len(a)
        if expr.kind == "index":
            index = self.evaluate(expr.children[1], env)
            if index >= len(a):
                raise Fault("list index out of bounds", expr.at)
            return a[index]
        if expr.kind == "if":
            return self.evaluate(expr.children[1 if a else 2], env)
        if op == "!":
            return not a
        if (op == "&&" and not a) or (op == "||" and a):
            return a
        b = self.evaluate(expr.children[1], env)
        if op in ("&&", "||"):
            return b
        if op == "==":
            return a == b
        if op == "!=":
            return a != b
        if op == "<":
            return a < b
        if op == "<=":
            return a <= b
        if op == ">":
            return a > b
        if op == ">=":
            return a >= b
        if op == "+":
            result = a + b
        elif op == "-":
            result = a - b
        elif op == "*":
            result = a * b
        elif b == 0:
            raise Fault("division by zero" if op == "/" else "remainder by zero", expr.at)
        elif op == "/":
            result = a // b
        else:
            result = a % b
        if not 0 <= result <= MAX_INTEGER[expr.ty]:
            raise Fault(f"{expr.ty} {'underflow' if result < 0 else 'overflow'}", expr.at)
        return result

    def invoke(self, fn, args, *, verify_entry=False):
        if self.remaining == 0:
            raise Limit("function-call budget exhausted", fn.name)
        self.remaining -= 1
        env = {token.text: value for (token, _), value in zip(fn.params, args)}
        for clause in fn.requires:
            if not self.evaluate(clause, env):
                if verify_entry:
                    raise Excluded()
                raise Fault(f"precondition failed in {fn.name.spelling}", clause.at)
        for token, expr in fn.locals:
            env[token.text] = self.evaluate(expr, env)
        result = self.evaluate(fn.body, env)
        env["result"] = result
        for clause in fn.ensures:
            if not self.evaluate(clause, env):
                detail = f" (result={display(result)})" if fn.returns in MAX_INTEGER or fn.returns == "bool" else ""
                raise PostconditionFault(f"postcondition failed in {fn.name.spelling}{detail}",
                                         clause.at, result=result)
        return result


def input_count(fn):
    if any(element_type(ty) for _, ty in fn.params):
        raise Limit(f"INCONCLUSIVE {fn.name.text}: exhaustive list domains are unsupported", fn.name)
    if any(ty in ("u64", "u128") for _, ty in fn.params):
        raise Limit(f"INCONCLUSIVE {fn.name.text}: exhaustive u64/u128 inputs are unsupported; use prove", fn.name)
    if any(ty not in DOMAINS for _, ty in fn.params):
        raise Limit(f"INCONCLUSIVE {fn.name.text}: exhaustive text and aggregate inputs are unsupported", fn.name)
    return prod(len(DOMAINS[ty]) for _, ty in fn.params)


def verify(functions, fn, maximum=DEFAULT_MAX_CASES):
    total = input_count(fn)
    if total > maximum:
        raise Limit(f"INCONCLUSIVE {fn.name.text}: domain has {total} inputs, limit is {maximum}", fn.name)
    admitted = 0
    for args in product(*(DOMAINS[ty] for _, ty in fn.params)):
        try:
            Machine(functions).invoke(fn, args, verify_entry=True)
        except Excluded:
            continue
        except (Fault, Limit) as error:
            witness = ", ".join(f"{t.text}={display(v)}" for (t, _), v in zip(fn.params, args))
            status = "INCONCLUSIVE" if isinstance(error, Limit) else "COUNTEREXAMPLE"
            raise type(error)(f"{status} {fn.name.text}({witness}): {error}", error.at) from None
        admitted += 1
    if not admitted:
        raise Fault(f"VACUOUS {fn.name.text}: all {total} inputs excluded", fn.name)
    return f"PASS {fn.name.text}: {admitted} admitted, {total - admitted} excluded, {total} total"


def compare(functions, left, right, maximum=DEFAULT_MAX_CASES):
    """Compare admission and values for two functions on their complete shared type domain."""
    left_types = [ty for _, ty in left.params]
    if left_types != [ty for _, ty in right.params] or left.returns != right.returns:
        raise SatedError("compare needs matching parameter types in order and the same return type")
    total = input_count(left)
    if total > maximum:
        raise Limit(f"INCONCLUSIVE: domain has {total} inputs, limit is {maximum}", left.name)
    excluded = object()
    admitted = 0
    for args in product(*(DOMAINS[ty] for ty in left_types)):
        values = []
        for fn in (left, right):
            try:
                value = Machine(functions).invoke(fn, args, verify_entry=True)
            except Excluded:
                value = excluded
            except (Fault, Limit) as error:
                status = "INCONCLUSIVE" if isinstance(error, Limit) else "COUNTEREXAMPLE"
                replay = ", ".join(map(display, args))
                raise type(error)(f"{status} {fn.name.text}({replay}): {error}", error.at) from None
            values.append(value)
        if values[0] != values[1]:
            outcomes = ["excluded" if v is excluded else display(v) for v in values]
            replay = ", ".join(map(display, args))
            raise Fault(f"MISMATCH ({replay}): {left.name.text}={outcomes[0]}, "
                        f"{right.name.text}={outcomes[1]}", right.name)
        admitted += values[0] is not excluded
    if not admitted:
        raise Fault(f"VACUOUS: both functions excluded all {total} inputs", left.name)
    return f"MATCH {left.name.text} == {right.name.text}: {admitted} admitted, {total-admitted} excluded, {total} total"
