"""Load and check local imports, resolving each canonical file once per project."""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath

from .checker import check
from .syntax import SatedError, LIMIT_BYTES, Module, Parser, Token


def read_source(path, label):
    with path.open("rb") as stream:
        data = stream.read(LIMIT_BYTES + 1)
    return decode_source(data, label)


def decode_source(data, label):
    at = Token("", 1, 1, label)
    if len(data) > LIMIT_BYTES:
        raise SatedError(f"source exceeds {LIMIT_BYTES} bytes", at)
    try:
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as error:
        raise SatedError(f"expected UTF-8 source at byte {error.start + 1}", at) from None


def load_project(entry, *, buffers=None):
    try:
        root = Path(entry).resolve()
    except (OSError, RuntimeError) as error:
        raise SatedError(f"cannot resolve entry file: {error}") from None
    project = Module()
    project.source_hashes = {}
    seen = {}
    active = []

    def label(path):
        return os.path.relpath(path, root.parent)

    def visit(path, origin=None):
        if path in active:
            cycle = active[active.index(path):] + [path]
            raise SatedError("import cycle: " + " -> ".join(map(label, cycle)), origin)
        if path in seen:
            return seen[path]
        if len(seen) + len(active) >= 128:
            raise SatedError("project exceeds 128 modules", origin)
        try:
            if buffers is not None and path in buffers:
                source = decode_source(buffers[path], label(path))
            elif path.is_file():
                source = read_source(path, label(path))
            else:
                raise SatedError(f"module not found: {label(path)}", origin)
        except OSError as error:
            raise SatedError(f"cannot read {label(path)}: {error.strerror}", origin) from None
        project.source_hashes[label(path)] = hashlib.sha256(source.encode("utf-8")).hexdigest()
        prefix = "" if path == root else label(path) + "::"
        parser = Parser(source, label(path), prefix)
        active.append(path)
        while parser.accept("import"):
            at = parser.here
            try:
                relative = json.loads(at.text) if at.text.startswith('"') else None
            except ValueError:
                relative = None
            if (not isinstance(relative, str) or not relative.endswith(".sated")
                    or PureWindowsPath(relative).anchor or "\\" in relative
                    or any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in relative)):
                raise SatedError("expected a relative .sated import path in double quotes", at)
            parser.take()
            parser.want("as")
            alias = parser.name()
            parser.want(";")
            if alias.text in parser.imports:
                raise SatedError(f"duplicate import alias '{alias.text}'", alias)
            try:
                target = (path.parent / relative).resolve()
            except (OSError, RuntimeError) as error:
                raise SatedError(f"cannot resolve import '{relative}': {error}", at) from None
            parser.imports[alias.text] = visit(target, at)
        module = parser.program(allow_types_only=path != root)
        project.types.update(module.types)
        project.update(module)
        project.streams.update(module.streams)
        active.pop()
        seen[path] = parser
        return parser

    main = visit(root)
    project.entries = main.module
    project.entry_points = dict(main.module)
    for alias, dep in main.imports.items():
        for fn in dep.module.values():
            project.entry_points[alias + "." + fn.name.spelling] = fn
    project.stream_entries = dict(main.module.streams)
    for alias, dep in main.imports.items():
        for stream in dep.module.streams.values():
            project.stream_entries[alias + "." + stream.name.spelling] = stream
    project.sources = tuple(seen)
    return check(project)
