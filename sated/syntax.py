"""Tokens, source locations, and the Sated grammar."""
from dataclasses import dataclass, field, replace
import re
import json


class SatedError(Exception):
    def __init__(self, message, at=None):
        super().__init__(message)
        self.at = at

    def render(self, path):
        if self.at is None:
            return f"{path}: {self}"
        return f"{self.at.file or path}:{self.at.line}:{self.at.column}: {self}"


@dataclass(frozen=True)
class Token:
    text: str
    line: int
    column: int
    file: str = ""

    # Preserve the original lexeme span when module resolution qualifies its name.
    utf16_span: tuple[int, int] = field(default=(0, 0), compare=False, repr=False)

    @property
    def spelling(self):
        return self.text.rsplit("::", 1)[-1]


@dataclass
class Expr:
    kind: str
    at: Token
    children: tuple = ()
    bindings: tuple = ()
    ty: str = ""  # Filled by the type checker before either backend runs.


@dataclass(frozen=True)
class Function:
    name: Token
    params: tuple
    returns: str
    requires: tuple
    ensures: tuple
    locals: tuple
    body: Expr
    authorization_count: int = 0


@dataclass(frozen=True)
class Aggregate:
    kind: str
    fields: dict


@dataclass(frozen=True)
class Stream:
    name: Token
    initial: Token
    step: Token


class Module(dict):
    """Functions and the named types in their source file."""

    def __init__(self):
        super().__init__()
        self.types = {}
        self.streams = {}


MAX_TEXT_BYTES = 65535


def validate_text(value, at=None):
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        raise SatedError("expected valid UTF-8 text", at) from None
    if size > MAX_TEXT_BYTES:
        raise SatedError(f"text exceeds {MAX_TEXT_BYTES} UTF-8 bytes", at)
    return value


MAX_INTEGER = {f"u{bits}": (1 << bits) - 1 for bits in (8, 16, 64, 128)}
SCALARS = (*MAX_INTEGER, "bool")
MAX_LIST = 255


def element_type(ty):
    return ty[5:-1] if ty.startswith("list<") else None


LIMIT_BYTES = 131072
MAX_DEPTH = 32
KEYWORDS = set("fn let if else requires ensures result true false u8 bool".split())
PRECEDENCE = {op: level for level, ops in enumerate(
    ("||", "&&", "== !=", "< <= > >=", "+ -", "* / %"), start=1
) for op in ops.split()}
LEXEME = re.compile(
    r'"(?:[^"\\\x00-\x1f]|\\[^\n])*"|'
    r"//[^\n]*|[ \t\r\n]+|[A-Za-z_][A-Za-z_0-9]*|[0-9]+(?:u16|u64|u128)?|"
    r"->|==|!=|<=|>=|&&|\|\||[(){}:,;=!<>+*/%\-]|."
)
IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]*\Z")


def tokenize(source, file=""):
    if len(source.encode("utf-8")) > LIMIT_BYTES:
        raise SatedError(f"source exceeds {LIMIT_BYTES} bytes")
    line = column = 1
    utf16_column = 0
    for match in LEXEME.finditer(source):
        value = match[0]
        token_line, token_column, start = line, column, utf16_column
        lines = value.count("\n")
        if lines:
            line += lines
            column = len(value) - value.rfind("\n")
            utf16_column = column - 1  # Only whitespace lexemes span lines.
        else:
            column += len(value)
            utf16_column += len(value) if value.isascii() else len(value.encode("utf-16-le")) // 2
        if value.startswith("//") or value[0] in " \t\r\n":
            continue
        yield Token(value, token_line, token_column, file, (start, utf16_column))
    yield Token("<end>", line, column, file, (utf16_column, utf16_column))


class Parser:
    def __init__(self, source, file="", prefix=""):
        self.prefix = prefix
        self.imports = {}
        self.module = Module()
        self.tokens = iter(tokenize(source, file))
        self.here = next(self.tokens)
        self.after = next(self.tokens, None)

    def take(self):
        old = self.here
        self.here = self.after
        self.after = next(self.tokens, None)
        return old

    def accept(self, value):
        if self.here.text == value:
            return self.take()
        return None

    def want(self, value):
        if self.here.text != value:
            raise SatedError(f"expected '{value}', found '{self.here.text}'", self.here)
        return self.take()

    def name(self):
        if self.here.text in KEYWORDS or not IDENT.fullmatch(self.here.text):
            raise SatedError(f"expected a name, found '{self.here.text}'", self.here)
        return self.take()

    def binding(self):
        token = self.name()
        if token.text in self.imports:
            raise SatedError(f"binding conflicts with import alias '{token.text}'", token)
        return token

    def exported(self, alias, types_only=False):
        self.want(".")
        member = self.name()
        dep = self.imports[alias.text]
        key = dep.prefix + member.text
        if key not in dep.module.types and (types_only or key not in dep.module):
            raise SatedError(f"module '{alias.text}' has no such export '{member.text}'", member)
        return replace(member, text=key)

    def scalar(self):
        if self.here.text not in SCALARS:
            raise SatedError("expected a type (u8, u16, u64, u128 or bool)", self.here)
        return self.take().text

    def list_element(self):
        if self.here.text in ("u64", "u128"):
            raise SatedError("list elements must be u8, u16 or bool", self.here)
        return self.scalar()

    def typename(self):
        if self.here.text in self.imports and self.after.text == ".":
            return self.exported(self.take(), types_only=True).text
        if self.accept("list"):
            self.want("<")
            elem = self.list_element()
            self.want(">")
            return f"list<{elem}>"
        if self.prefix + self.here.text in self.module.types:
            return self.prefix + self.take().text
        if self.here.text == "text":
            return self.take().text
        return self.scalar()

    def series(self, item, end=")"):
        values = []
        if not self.accept(end):
            values.append(item())
            while self.accept(","):
                values.append(item())
            self.want(end)
        return tuple(values)

    def param(self):
        name = self.name()
        self.want(":")
        return (name, self.typename())

    def expression(self, minimum=1, depth=1):
        if depth > MAX_DEPTH:
            raise SatedError(f"expression nesting exceeds {MAX_DEPTH}", self.here)
        at = self.here
        if self.accept("!"):
            left = Expr("unary", at, (self.expression(7, depth + 1),))
        elif self.accept("("):
            left = self.expression(depth=depth + 1)
            self.want(")")
        elif self.accept("if"):
            cond = self.expression(depth=depth + 1)
            self.want("{")
            yes = self.expression(depth=depth + 1)
            self.want("}")
            self.want("else")
            self.want("{")
            no = self.expression(depth=depth + 1)
            self.want("}")
            left = Expr("if", at, (cond, yes, no))
        elif at.text.startswith('"'):
            self.take()
            try:
                value = json.loads(at.text)
            except ValueError:
                raise SatedError("invalid text literal or escape", at) from None
            left = Expr("text", at, bindings=(validate_text(value, at),))
        elif self.accept("["):
            elem = self.list_element()
            self.want(":")
            items = self.series(lambda: self.expression(depth=depth + 1), "]")
            if len(items) > MAX_LIST:
                raise SatedError(f"list exceeds {MAX_LIST} elements", at)
            left = Expr("list", at, items, (elem,))
        elif at.text in ("true", "false") or re.fullmatch("[0-9]+(?:u16|u64|u128)?", at.text):
            self.take()
            left = Expr("literal", at)
        else:
            if not self.accept("result"):
                self.name()
            imported = at.text in self.imports and self.here.text == "."
            if imported:
                at = self.exported(at)
            if (at.text == "fold" and IDENT.fullmatch(self.here.text)
                    and self.after is not None and self.after.text == "in"):
                index = self.binding()
                self.want("in")
                count = self.expression(depth=depth + 1)
                self.want("from")
                accumulator = self.binding()
                self.want("=")
                initial = self.expression(depth=depth + 1)
                self.want("{")
                step = self.expression(depth=depth + 1)
                self.want("}")
                left = Expr("fold", at, (count, initial, step), (index, accumulator))
            elif self.accept("("):
                callee = at if imported else replace(at, text=self.prefix + at.text)
                left = Expr("call", callee, self.series(lambda: self.expression(depth=depth + 1)))
            else:
                left = Expr("name", at)
        while self.here.text in ("[", "."):
            postfix = self.take()
            if postfix.text == "[":
                index = self.expression(depth=depth + 1)
                self.want("]")
                left = Expr("index", postfix, (left, index))
            else:
                if not IDENT.fullmatch(self.here.text):
                    raise SatedError("expected a member name after '.'", self.here)
                member = self.take()
                if self.accept("("):
                    args = self.series(lambda: self.expression(depth=depth + 1))
                    left = Expr("method", member, (left, *args))
                else:
                    left = Expr("member", member, (left,))
        while PRECEDENCE.get(self.here.text, 0) >= minimum:
            operator = self.take()
            right = self.expression(PRECEDENCE[operator.text] + 1, depth + 1)
            left = Expr("binary", operator, (left, right))
        return left

    def function(self):
        self.want("fn")
        name = self.binding()
        name = replace(name, text=self.prefix + name.text)
        self.want("(")
        params = self.series(self.param)
        self.want("->")
        for param, _ in params:
            if param.text in self.imports:
                raise SatedError(f"parameter conflicts with import alias '{param.text}'", param)
        returns = self.typename()
        requires, ensures, bindings = [], [], []
        authorization = []
        for keyword, clauses in (("authorizes", authorization), ("requires", requires), ("ensures", ensures)):
            while self.accept(keyword):
                clauses.append(self.expression())
                self.want(";")
        self.want("{")
        while self.accept("let"):
            local = self.binding()
            self.want("=")
            bindings.append((local, self.expression()))
            self.want(";")
        body = self.expression()
        self.want("}")
        return Function(name, params, returns, tuple(authorization + requires), tuple(ensures), tuple(bindings), body, len(authorization))

    def aggregate(self):
        kind = self.take().text
        name = self.binding()
        if not name.text[0].isupper():
            raise SatedError("a type name must start with an uppercase letter", name)
        name = replace(name, text=self.prefix + name.text)
        if name.text in self.module or name.text in self.module.types or name.text in self.module.streams:
            raise SatedError("duplicate type or function name", name)
        self.want("(")
        fields = self.series(self.param)
        if not 1 <= len(fields) <= 16:
            raise SatedError("expected 1 to 16 fields or alternatives", name)
        named = {}
        for field, ty in fields:
            if field.text in named or (kind == "variant" and field.text.startswith("is_")):
                raise SatedError("duplicate or reserved field name", field)
            if ty not in (*SCALARS, "text"):
                schema = self.module.types.get(ty)
                if schema is None:
                    schema = next((dep.module.types[ty] for dep in self.imports.values()
                                   if ty in dep.module.types), None)
                if schema is None or kind != "variant" or schema.kind != "record":
                    raise SatedError("fields take scalar or text values; variants can also carry a record", field)
            named[field.text] = ty
        self.module.types[name.text] = Aggregate(kind, named)

    def stream(self):
        self.want("stream")
        name = self.binding()
        key = self.prefix + name.text
        if key in self.module or key in self.module.types or key in self.module.streams:
            raise SatedError("duplicate stream or declaration", name)
        self.want("from")
        initial = self.callback()
        self.want("using")
        step = self.callback()
        self.want(";")
        self.module.streams[key] = Stream(replace(name, text=key), initial, step)

    def callback(self):
        at = self.name()
        if at.text in self.imports and self.here.text == ".":
            return self.exported(at)
        return replace(at, text=self.prefix + at.text)

    def program(self, allow_types_only=False):
        functions = self.module
        while self.here.text != "<end>":
            if self.here.text in ("record", "variant"):
                self.aggregate()
                continue
            if self.here.text == "stream":
                self.stream()
                continue
            fn = self.function()
            if fn.name.text in functions or fn.name.text in functions.types or fn.name.text in functions.streams:
                raise SatedError("duplicate function", fn.name)
            if len(functions) >= 128:
                raise SatedError("module exceeds 128 functions", fn.name)
            functions[fn.name.text] = fn
        if not functions and not functions.streams and not (allow_types_only and functions.types):
            raise SatedError("expected at least one function", self.here)
        return functions
