"""Name resolution, type checking and acyclic call graph validation."""
from difflib import get_close_matches

from .syntax import SatedError, MAX_DEPTH, MAX_INTEGER, Parser, element_type


def integer_value(text, ty, at=None):
    maximum = MAX_INTEGER[ty]
    if (not text.isascii() or not text.isdecimal() or len(text) > len(str(maximum))
            or (len(text) > 1 and text[0] == "0") or int(text) > maximum):
        raise SatedError(f"expected a decimal {ty} from 0 to {maximum} without leading zeros", at)
    return int(text)


def declare(env, token, ty):
    if token.text in env:
        raise SatedError(f"duplicate binding '{token.text}'", token)
    env[token.text] = ty


def expect(actual, expected, at):
    if actual != expected:
        raise SatedError(f"expected {expected}, found {actual}", at)


def expect_integer(ty, at):
    if ty not in MAX_INTEGER:
        raise SatedError(f"expected an unsigned integer, found {ty}", at)


def load(source):
    return check(Parser(source).program())


def check(functions):
    graph = {name: set() for name in functions}

    def infer(expr, env, calls, depth=1):
        expr.ty = infer_type(expr, env, calls, depth)
        return expr.ty

    def infer_type(expr, env, calls, depth):
        if depth > MAX_DEPTH:
            raise SatedError(f"expression tree exceeds {MAX_DEPTH} levels", expr.at)
        op = expr.at.text
        if expr.kind == "text":
            return "text"
        schema = functions.types.get(op)
        if expr.kind == "call" and schema and schema.kind == "record":
            if len(expr.children) != len(schema.fields):
                raise SatedError(f"{op} expects {len(schema.fields)} fields", expr.at)
            for child, ty in zip(expr.children, schema.fields.values()):
                expect(infer(child, env, calls, depth + 1), ty, child.at)
            expr.kind = "record"
            return op
        if expr.kind == "method":
            base, *args = expr.children
            owner = base.at.text
            if "::" not in owner:
                owner = prefix + owner
            schema = functions.types.get(owner)
            if base.kind == "name" and base.at.text not in env and schema and schema.kind == "variant":
                if op not in schema.fields or len(args) != 1:
                    raise SatedError(f"expected a declared {owner} alternative with one payload", expr.at)
                expect(infer(args[0], env, calls, depth + 1), schema.fields[op], args[0].at)
                expr.kind, expr.children = "variant", tuple(args)
                return owner
            if op not in ("contains", "before", "after") or len(args) != 1:
                raise SatedError("expected a text method with one delimiter", expr.at)
            for child in expr.children:
                expect(infer(child, env, calls, depth + 1), "text", child.at)
            return "bool" if op == "contains" else "text"
        if expr.kind == "member":
            child, = expr.children
            ty = infer(child, env, calls, depth + 1)
            schema = functions.types.get(ty)
            if schema:
                if op in schema.fields:
                    expr.kind = "field" if schema.kind == "record" else "payload"
                    return schema.fields[op]
                if schema.kind == "variant" and op.startswith("is_") and op[3:] in schema.fields:
                    expr.kind = "tag_test"
                    return "bool"
            if ty == "text" and op in ("length", "byte_length", "fits_u16", "to_u16"):
                expr.kind = "text_property"
                return "bool" if op == "fits_u16" else "u16"
            if op == "length" and element_type(ty):
                expr.kind = "length"
                return "u8"
            if op in MAX_INTEGER:
                expect_integer(ty, expr.at)
                expr.kind = "cast"
                return op
            raise SatedError(f"{ty} has no member '{op}'", expr.at)
        if expr.kind == "name":
            if op not in env:
                similar = get_close_matches(op, env, n=1, cutoff=0.75)
                hint = f"; did you mean '{similar[0]}'?" if similar else ""
                raise SatedError(f"unknown value '{op}'{hint}", expr.at)
            return env[op]
        if expr.kind == "literal":
            if op in ("true", "false"):
                return "bool"
            digits, suffix, width = op.partition("u")
            ty = suffix + width if suffix else "u8"
            integer_value(digits, ty, expr.at)
            return ty
        if expr.kind == "call":
            if calls is None:
                raise SatedError("function calls are only allowed in function bodies", expr.at)
            if op not in functions:
                raise SatedError(f"unknown function '{op}'", expr.at)
            fn = functions[op]
            if len(expr.children) != len(fn.params):
                raise SatedError(f"'{op}' expects {len(fn.params)} arguments", expr.at)
            calls.add(op)
            for arg, (_, ty) in zip(expr.children, fn.params):
                expect(infer(arg, env, calls, depth + 1), ty, arg.at)
            return fn.returns
        if expr.kind == "fold":
            count, initial, step = expr.children
            index, accumulator = expr.bindings
            count_ty = infer(count, env, calls, depth + 1)
            expect_integer(count_ty, count.at)
            ty = infer(initial, env, calls, depth + 1)
            scope = env.copy()
            declare(scope, index, count_ty)
            declare(scope, accumulator, ty)
            expect(infer(step, scope, calls, depth + 1), ty, step.at)
            return ty
        types = [infer(child, env, calls, depth + 1) for child in expr.children]
        if expr.kind == "list":
            elem, = expr.bindings
            for actual, child in zip(types, expr.children):
                expect(actual, elem, child.at)
            return f"list<{elem}>"
        if expr.kind in ("length", "index"):
            elem = element_type(types[0])
            if elem is None:
                raise SatedError("expected a list", expr.at)
            if expr.kind == "length":
                return "u8"
            expect_integer(types[1], expr.children[1].at)
            return elem
        if expr.kind == "cast":
            expect_integer(types[0], expr.at)
            return op
        if expr.kind == "if":
            expect(types[0], "bool", expr.children[0].at)
            expect(types[2], types[1], expr.children[2].at)
            return types[1]
        if op in ("==", "!="):
            expect(types[1], types[0], expr.at)
            return "bool"
        if op in ("!", "&&", "||"):
            wanted = "bool"
        else:
            wanted = types[0]
            expect_integer(wanted, expr.at)
        for ty, child in zip(types, expr.children):
            expect(ty, wanted, child.at)
        return wanted if op in ("+", "-", "*", "/", "%") else "bool"

    for name, fn in functions.items():
        prefix = name.removesuffix(fn.name.spelling)
        if len(fn.params) > 16:
            raise SatedError("a function can take at most 16 parameters", fn.name)
        env = {}
        for token, ty in fn.params:
            declare(env, token, ty)
        for clause in fn.requires:
            expect(infer(clause, env, None), "bool", clause.at)
        for clause in fn.ensures:
            expect(infer(clause, {**env, "result": fn.returns}, None), "bool", clause.at)
        for token, expr in fn.locals:
            declare(env, token, infer(expr, env, graph[name]))
        expect(infer(fn.body, env, graph[name]), fn.returns, fn.body.at)

    heights = {}

    def height(name, path):
        if name in path:
            cycle = path[path.index(name):] + (name,)
            raise SatedError("recursive call cycle: " + " -> ".join(cycle), functions[name].name)
        if len(path) >= 8:
            raise SatedError("call chain exceeds 8 functions", functions[name].name)
        if name not in heights:
            heights[name] = 1 + max((height(dep, path + (name,)) for dep in sorted(graph[name])), default=0)
        if heights[name] > 8:
            raise SatedError("call chain exceeds 8 functions", functions[name].name)
        return heights[name]

    for name in functions:
        height(name, ())
    for stream in functions.streams.values():
        initial = functions.get(stream.initial.text)
        step = functions.get(stream.step.text)
        if initial is None or initial.params:
            raise SatedError("stream initializer must be a function with no parameters", stream.initial)
        if step is None or [ty for _, ty in step.params] != [initial.returns, "text", "u16"]:
            raise SatedError("stream step parameters must be (state, text, u16)", stream.step)
        result = functions.types.get(step.returns)
        if (result is None or result.kind != "variant" or set(result.fields) != {"ok", "err"}
                or result.fields["ok"] != initial.returns):
            raise SatedError("stream step must return a variant with ok(state) and err(error)", stream.step)
    return functions
