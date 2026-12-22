"""Command line entry point for the Sated experiment."""
import argparse
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from . import FULL_NAME, __version__
from .checker import integer_value
from .modules import load_project
from .native import emit
from .runtime import DEFAULT_MAX_CASES, Fault, Limit, Machine, compare, display, verify
from .stream_io import StreamError, process
from .syntax import SatedError, LIMIT_BYTES, MAX_INTEGER, MAX_LIST, element_type, validate_text


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise SatedError(f"duplicate record field '{key}'")
        obj[key] = value
    return obj


def input_value(text, ty, types=None):
    schema = types.get(ty) if types else None
    if schema and schema.kind == "record":
        try:
            obj = json.loads(text, object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            raise SatedError(f"expected a JSON object for {ty}") from None
        if not isinstance(obj, dict) or obj.keys() != schema.fields.keys():
            raise SatedError(f"{ty} expects exactly these fields: {', '.join(schema.fields)}")
        result = {}
        for key, field_type in schema.fields.items():
            value = obj[key]
            if field_type == "text" and isinstance(value, str):
                result[key] = validate_text(value)
                continue
            valid_bool = field_type == "bool" and isinstance(value, bool)
            valid_int = field_type in MAX_INTEGER and type(value) is int and 0 <= value <= MAX_INTEGER[field_type]
            if not (valid_bool or valid_int):
                raise SatedError(f"{ty}.{key} expects a {field_type} value")
            result[key] = value
        return result
    if ty == "text":
        return validate_text(text)
    elem = element_type(ty)
    if elem:
        if not (text.startswith("[") and text.endswith("]")):
            raise SatedError(f"expected a bracketed {ty}")
        items = text[1:-1].split(",") if text != "[]" else []
        if len(items) > MAX_LIST:
            raise SatedError(f"list exceeds {MAX_LIST} elements")
        return tuple(input_value(item, elem) for item in items)
    if ty in MAX_INTEGER:
        return integer_value(text, ty)
    if ty != "bool":
        raise SatedError(f"call {ty} parameters from a Sated function")
    if text not in ("true", "false"):
        raise SatedError("expected true or false")
    return text == "true"


def build(code, output, sources):
    if any(output.resolve() == source or (output.exists() and output.samefile(source))
           for source in sources):
        raise SatedError("choose an output different from the source file")
    compiler = shutil.which("cc")
    if compiler is None:
        raise SatedError("build needs a C99 compiler named cc on PATH")
    with tempfile.TemporaryDirectory(prefix=".sated-build-", dir=output.parent) as temp:
        c_file = Path(temp) / "program.c"
        binary = Path(temp) / "program"
        c_file.write_text(code, encoding="utf-8")
        result = subprocess.run([compiler, "-std=c99", "-O2", str(c_file), "-o", str(binary)])
        if result.returncode:
            raise SatedError(f"C compiler failed (exit {result.returncode})")
        os.replace(binary, output)


def read_editor_buffers(stream):
    # A batch has its own transport limit; each visited source retains LIMIT_BYTES.
    limit = 8 * 1024 * 1024
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise SatedError("editor snapshot exceeds 8 MiB")
    try:
        snapshot = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
        if not isinstance(snapshot, dict) or len(snapshot) > 128:
            raise SatedError("expected an object with at most 128 editor buffers")
        buffers = {}
        for name, source in snapshot.items():
            if not name or not isinstance(source, str):
                raise SatedError("expected file paths mapped to source text")
            path = Path(name).resolve()
            if path in buffers:
                raise SatedError(f"duplicate editor buffer: {name}")
            buffers[path] = source.encode("utf-8")
        return buffers
    except (ValueError, RuntimeError, OSError) as error:
        raise SatedError(f"invalid editor snapshot: {error}") from None


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sated", description=f"Sated — {FULL_NAME}.")
    parser.add_argument("--version", action="version", version=f"Sated {__version__}")
    subs = parser.add_subparsers(dest="command", required=True)
    init = subs.add_parser("init", help="create a starter Sated project in a new or empty directory")
    init.add_argument("directory", type=Path)
    test = subs.add_parser("test", help="run .satedtest cases in the interpreter and native executable")
    test.add_argument("path", type=Path, nargs="?", default=Path("tests"))
    for name, help_text in (
        ("process", "reduce UTF-8 lines from a file or stdin"),
        ("check", "check names, types and the call graph"),
        ("run", "interpret one function with checked contracts"),
        ("verify", "enumerate a complete finite input domain"),
        ("prove", "prove a scalar, text, record or tagged-result contract using the pinned Lean toolchain"),
        ("compare", "compare admission and outputs across two complete input domains"),
        ("emit-move", "emit a Move function for an exhaustively checked sparse policy"),
        ("emit-rust", "emit the checked scalar kernel for a Rust host adapter"),
        ("emit-yul", "print strict Yul for a portable scalar entry"),
        ("emit-abi", "print its Ethereum ABI or a typed TypeScript ABI binding"),
        ("emit-c", "write C99 for an executable to stdout"),
        ("build", "compile a native executable using cc"),
    ):
        sub = subs.add_parser(name, help=help_text)
        sub.add_argument("file", type=Path)
        if name == "check":
            sub.add_argument("--json", action="store_true", help="emit diagnostics with UTF-16 editor ranges")
            inputs = sub.add_mutually_exclusive_group()
            inputs.add_argument("--buffers", action="store_true", help="read a JSON map of file paths to edited text from stdin")
            inputs.add_argument("--buffer", type=Path, metavar="FILE",
                             help="check FILE using its unsaved UTF-8 contents from stdin")
        if name == "verify":
            sub.add_argument("entry", nargs="?", help="default: verify every function in source order")
            sub.add_argument("--max-cases", type=int, default=DEFAULT_MAX_CASES)
        elif name == "compare":
            sub.add_argument("entry", help="left function")
            sub.add_argument("other", help="right function")
            sub.add_argument("--max-cases", type=int, default=DEFAULT_MAX_CASES)
        elif name != "check":
            sub.add_argument("entry")
        if name == "process":
            sub.add_argument("input", nargs="?", default="-")
            sub.add_argument("--output", default="-")
        if name == "run":
            sub.add_argument("values", nargs="*")
            sub.add_argument("--engine", choices=("ast", "ir"), default="ast",
                             help="use the source interpreter (default) or the portable scalar IR")
        if name == "prove":
            sub.add_argument("--witness", nargs="*", metavar="VALUE", help="one admitted input tuple")
            sub.add_argument("--timeout", type=int, default=30, metavar="SECONDS",
                             help="wall-clock budget per Lean invocation (default: 30 seconds)")
            proof_format = sub.add_mutually_exclusive_group()
            proof_format.add_argument("--json", action="store_true", help="emit a machine-readable source proof receipt")
            proof_format.add_argument("--emit-lean", action="store_true", help="print the checked Lean proof")
        if name == "emit-rust":
            sub.add_argument("--defer-bool", action="append", default=[], metavar="PARAM",
                             help="read a Boolean parameter lazily through a fallible Rust callback")
        if name in ("emit-rust", "emit-move"):
            sub.add_argument("--stateful", action="store_true", help="require an explicit authorization contract")
        if name == "emit-abi":
            sub.add_argument("--typescript", action="store_true", help="export a literal ABI for typed clients")
        if name == "build":
            sub.add_argument("-o", "--output", required=True, type=Path)
            sub.add_argument("--target", choices=("native", "sbpf", "sbpf-v2", "evm", "wasm"), default="native")
            sub.add_argument("--first-tag", type=int, help="check this bounded dispatch tag first on sBPF")
            sub.add_argument("--leaf-tag", type=int, help="prefer this tag within a small dispatch subtree on sBPF v2")
            sub.add_argument("--subtree-tag", type=int, action="append", default=[],
                             help="prefer this tag within its small balanced dispatch subtree on sBPF v2")
            sub.add_argument("--outline-scalar", metavar="FUNCTION",
                             help="emit a separate call to one scalar helper on sBPF v2")
            sub.add_argument("--solana-entry-r0", action="store_true",
                             help="reuse the zero initial r0 supplied by the Solana program loader")
            sub.add_argument("--return-limit", type=int, choices=(0, 1, 2, 4, 5, 8), default=0,
                             help="inline sBPF v2 return sequences up to this instruction count")
            sub.add_argument("--platform-tools", type=Path, help="path to Anza platform-tools for sBPF")
    args = parser.parse_args(argv)
    if args.command == "build" and args.first_tag is not None and args.target not in ("sbpf", "sbpf-v2"):
        parser.error("--first-tag requires an sBPF target")
    if args.command == "build" and args.solana_entry_r0 and (args.target != "sbpf-v2" or not args.return_limit):
        parser.error("--solana-entry-r0 requires sbpf-v2 and a nonzero --return-limit")
    if args.command == "build" and args.outline_scalar is not None and args.target != "sbpf-v2":
        parser.error("--outline-scalar requires the sbpf-v2 target")
    if args.command == "build" and (args.leaf_tag is not None or args.subtree_tag
                                    or args.return_limit) and args.target != "sbpf-v2":
        parser.error("--leaf-tag, --subtree-tag and --return-limit require the sbpf-v2 target")
    # subprocess polls child pipes with a signed 32-bit millisecond timeout on Linux.
    if args.command == "prove" and not 1 <= args.timeout <= (2**31 - 1) // 1000:
        parser.error("--timeout must be a positive whole number of seconds within the system poll limit")
    if args.command == "init":
        from .project_init import init_project
        try:
            init_project(args.directory)
        except (OSError, ValueError) as error:
            print(error, file=sys.stderr)
            return 2
        print(f"Created Sated project in {args.directory}. See {args.directory / 'README.md'} to get started.")
        return 0
    if args.command == "test":
        from .test_runner import run_tests
        return run_tests(args.path)
    try:
        buffers = None
        if args.command == "check" and args.buffer is not None:
            try:
                buffer_path = args.buffer.resolve()
            except (OSError, RuntimeError) as error:
                raise SatedError(f"cannot resolve buffer file: {error}") from None
            buffers = {buffer_path: sys.stdin.buffer.read(LIMIT_BYTES + 1)}
        if args.command == "check" and args.buffers:
            buffers = read_editor_buffers(sys.stdin.buffer)
        functions = load_project(args.file, buffers=buffers)
        if args.command == "check":
            print("[]" if args.json else f"OK: {len(functions)} function(s) type-checked")
            return 0
        entries = functions.entry_points
        stream = functions.stream_entries.get(args.entry)
        if args.command == "process":
            if stream is None:
                raise SatedError(f"unknown stream '{args.entry}'")
            process(functions, stream, args.input, args.output)
            return 0
        if args.command == "build" and args.target in ("sbpf", "sbpf-v2"):
            from .sbpf import build_sbpf
            if args.entry not in entries or stream:
                raise SatedError("sBPF requires a pure function entry")
            build_sbpf(functions, entries[args.entry], args.output, args.platform_tools,
                       version=2 if args.target == "sbpf-v2" else 3, first_tag=args.first_tag,
                       leaf_tag=args.leaf_tag, subtree_tags=args.subtree_tag,
                       return_limit=args.return_limit, outline_scalar=args.outline_scalar,
                       solana_entry_r0=args.solana_entry_r0)
            print(f"Built {args.output}")
            return 0
        if stream and args.command == "build" and args.target != "native":
            raise SatedError(f"{args.target} requires a pure function entry")
        if stream and args.command in ("build", "emit-c"):
            from .native_stream import emit_stream
            code = emit_stream(functions, stream)
            if args.command == "build":
                build(code, args.output, functions.sources)
                print(f"Built {args.output}")
            else:
                sys.stdout.write(code)
            return 0
        if stream:
            raise SatedError(f"'{args.entry}' is a stream; use process or select a pure callback")
        if args.command == "verify" and args.entry is None and not functions.entries:
            raise SatedError("no local functions to verify; select an imported callback")
        entry = entries.get(args.entry)
        if args.entry is not None and entry is None:
            raise SatedError(f"unknown entry '{args.entry}'; available: {', '.join(entries)}")
        if args.command in ("verify", "compare") and args.max_cases < 1:
            raise SatedError("--max-cases must be positive")
        if args.command == "build" and args.target == "wasm":
            from .wasm import build_wasm
            build_wasm(functions, entry, args.output)
            print(f"Built {args.output}")
        elif args.command in ("emit-rust", "emit-move"):
            from .portable_ir import lower_entry
            from .wasm import rust_kernel
            if args.stateful and not entry.authorization_count:
                raise SatedError("stateful policy requires an explicit authorizes clause", entry.name)
            from .move import move_kernel
            program = lower_entry(functions, entry)
            if args.command == "emit-move":
                sys.stdout.write(move_kernel(program))
            elif args.defer_bool:
                from .wasm import deferred_kernel
                slots = {token.text: i for i, (token, _) in enumerate(entry.params)}
                for name in args.defer_bool:
                    if name not in slots:
                        raise SatedError(f"unknown deferred parameter '{name}'", entry.name)
                sys.stdout.write(deferred_kernel(program, {slots[name] for name in args.defer_bool}))
            else:
                sys.stdout.write(rust_kernel(program))
        elif args.command == "build" and args.target == "evm":
            from .evm import build_evm
            build_evm(functions, entry, args.output)
            print(f"Built {args.output}")
        elif args.command in ("emit-abi", "emit-yul"):
            from .evm import emit_yul, interface
            from .portable_ir import lower_entry
            program = lower_entry(functions, entry)
            abi = interface(entry)
            if args.command == "emit-yul":
                sys.stdout.write(emit_yul(program, abi)[0])
            else:
                data = json.dumps(abi, indent=2)
                print(f"export const abi = {data} as const;" if args.typescript else data)
        elif args.command == "compare":
            if args.other not in entries:
                raise SatedError(f"unknown entry '{args.other}'")
            print(compare(functions, entry, entries[args.other], args.max_cases))
        elif args.command == "prove":
            from .proof import default_witness, entry_fields, prove
            entry_fields(functions, entry)
            values = args.witness
            if values is None:
                values = [default_witness(functions, ty) for _, ty in entry.params]
            if len(values) != len(entry.params):
                raise SatedError(f"--witness expects {len(entry.params)} values", entry.name)
            witness = [input_value(value, ty, functions.types) for value, (_, ty) in zip(values, entry.params)]
            if args.json:
                try:
                    receipt = prove(functions, entry, witness, False, receipt=True, timeout_seconds=args.timeout)
                except (Limit, Fault) as error:
                    limited = isinstance(error, Limit)
                    print(json.dumps({"status": "inconclusive" if limited else "counterexample",
                                      "scope": "source contract", "entry": entry.name.text, "witness": witness,
                                      "normalized_sources_sha256": functions.source_hashes,
                                      "timeout_seconds": args.timeout, "reason": error.render(args.file)}))
                    return 3 if limited else 1
                print(json.dumps(receipt))
            else:
                print(prove(functions, entry, witness, args.emit_lean, timeout_seconds=args.timeout))
        elif args.command == "verify":
            for fn in ([entry] if entry else functions.entries.values()):
                print(verify(functions, fn, args.max_cases))
        elif args.command == "run":
            if len(args.values) != len(entry.params):
                raise SatedError(f"'{entry.name.text}' expects {len(entry.params)} arguments")
            values = [input_value(value, ty, functions.types) for value, (_, ty) in zip(args.values, entry.params)]
            if args.engine == "ir":
                from .portable_ir import execute, lower_entry
                result = execute(lower_entry(functions, entry), values)
            else:
                result = Machine(functions).invoke(entry, values)
            print(display(result))
        elif args.command == "emit-c":
            sys.stdout.write(emit(functions, entry))
        else:
            build(emit(functions, entry), args.output, functions.sources)
            print(f"Built {args.output}")
        return 0
    except StreamError as error:
        print(error, file=sys.stderr)
        return error.status
    except BrokenPipeError:
        return 1
    except Limit as error:
        print(error.render(args.file), file=sys.stderr)
        return 3
    except Fault as error:
        print(error.render(args.file), file=sys.stderr)
        return 1
    except (OSError, SatedError) as error:
        if args.command == "check" and args.json:
            path = args.file.absolute()
            token = error.at if isinstance(error, SatedError) else None
            line, start, end = 0, 0, 0
            if token is not None:
                if token.file:
                    path = path.resolve().parent / token.file
                line = token.line - 1
                start, end = token.utf16_span
            print(json.dumps([{"uri": path.as_uri(), "message": str(error),
                               "range": {"start": {"line": line, "character": start},
                                         "end": {"line": line, "character": end}}}]))
            return 2
        print(error.render(args.file) if isinstance(error, SatedError) else str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
