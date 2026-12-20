"""Run user-written .satedtest cases through both public Sated backends."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .modules import load_project
from .syntax import SatedError


SUITE_SUFFIX = ".satedtest"


class SuiteError(ValueError):
    """A suite could not be read or prepared."""


@dataclass(frozen=True)
class Case:
    location: str
    name: str
    stdin: bytes
    args: tuple
    exit_code: int
    expected: object


@dataclass(frozen=True)
class Suite:
    header: str
    source: Path
    mode: str
    entry: str
    cases: tuple


def unique_object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError(f"duplicate JSON key {name!r}")
        obj[name] = value
    return obj


def invalid_constant(word):
    raise ValueError(f"invalid JSON constant {word}")


def encode(value, *, sort_keys=False):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      sort_keys=sort_keys, separators=(",", ":"))


def read_suite(path):
    header = None
    cases = []
    names = set()
    with path.open("rb") as handle:
        for line, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            where = f"{path}:{line}"
            try:
                row = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                                 parse_constant=invalid_constant)
                encode(row).encode("utf-8")  # reject unpaired surrogates anywhere in the file
            except (ValueError, RecursionError) as exc:
                raise SuiteError(f"{where}: invalid UTF-8 or JSON: {exc}") from None
            if not isinstance(row, dict):
                raise SuiteError(f"{where}: expected a JSON object")
            if header is None:
                mode = "stream" if "stream" in row else "function"
                if set(row) != {"source", mode} or not all(
                        isinstance(v, str) and v.strip() and "\0" not in v for v in row.values()):
                    raise SuiteError(f"{where}: header needs a source and one stream or function name")
                header = where
                source = (path.parent / row["source"]).resolve()
                entry = row[mode]
                continue
            input_key = "input" if mode == "stream" else "args"
            is_error = "error" in row
            result_key = "error" if is_error else "expect"
            if set(row) != {"name", input_key, result_key} or (is_error and mode != "stream"):
                raise SuiteError(f"{where}: expected name, {input_key} and "
                                 + ("exactly one of expect or error" if mode == "stream" else "expect"))
            name = row["name"]
            if not isinstance(name, str) or not name.strip() or not name.isprintable() or name in names:
                raise SuiteError(f"{where}: case name must be printable, nonempty and unique within its file")
            names.add(name)
            data, args = b"", ()
            if mode == "stream":
                if not isinstance(row["input"], str):
                    raise SuiteError(f"{where}: input must be a string")
                data = row["input"].encode("utf-8")
            else:
                if not isinstance(row["args"], list) or not all(
                        isinstance(v, str) and "\0" not in v for v in row["args"]):
                    raise SuiteError(f"{where}: args must be an array of CLI strings without NUL")
                args = tuple(row["args"])
            value = {"err": row["error"]} if is_error else row["expect"]
            cases.append(Case(where, name, data, args, int(is_error), value))
    if not cases:
        raise SuiteError(f"{path}: no test cases found (0 cases run)")
    return Suite(header, source, mode, entry, tuple(cases))


def discover(path):
    if path.is_file():
        if path.suffix != SUITE_SUFFIX:
            raise SuiteError(f"{path}: expected a .satedtest file")
        return [read_suite(path)]
    if not path.is_dir():
        raise SuiteError(f"{path}: no such suite file or directory")

    def unreadable(error):
        raise error
    files = sorted(Path(parent) / name for parent, _, names in os.walk(path, onerror=unreadable)
                   for name in names if name.endswith(SUITE_SUFFIX))
    if not files:
        raise SuiteError(f"{path}: no .satedtest cases found (0 cases run)")
    return [read_suite(file) for file in files]


def invoke(cmd, cwd, data=b""):
    return subprocess.run(cmd, cwd=cwd, input=data, capture_output=True)


def expected_output(proc, case):
    channel = "stderr" if case.exit_code else "stdout"
    raw = getattr(proc, channel)
    quiet = proc.stdout if case.exit_code else proc.stderr
    if proc.returncode != case.exit_code or quiet:
        return (f"expected exit {case.exit_code} with only {channel}\n"
                f"    actual exit {proc.returncode}, stdout={proc.stdout!r}, stderr={proc.stderr!r}")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_constant=invalid_constant)
        if encode(value, sort_keys=True) == encode(case.expected, sort_keys=True):
            return None
        actual = encode(value)
    except (ValueError, RecursionError):
        actual = repr(raw)
    return f"expected {channel} {encode(case.expected)}\n    actual {channel}   {actual}"


def run_case(suite, case, cli, root, binary, work):
    stream = suite.mode == "stream"
    verb = "process" if stream else "run"
    args = ["--", suite.source, suite.entry, *case.args]
    errors = []
    outputs = []
    for backend in ("interpreter", "native"):
        cmd = cli + [verb, *args] if backend == "interpreter" else [binary, *case.args]
        proc = invoke(cmd, root, case.stdin)
        observed = (proc.returncode, proc.stdout, proc.stderr)
        outputs.append(observed)
        difference = expected_output(proc, case)
        if difference:
            errors.append(f"{backend}: {difference}")
        if stream:
            # Give each execution a fresh prior file, regardless of earlier test outcomes.
            report = work / "report.json"
            prior = b"old report\n"
            report.write_bytes(prior)
            named = (cli + [verb, "--output", report, *args] if backend == "interpreter"
                     else [binary, "--output", report])
            result = invoke(named, root, case.stdin)
            wanted = prior if case.exit_code else proc.stdout
            actual = report.read_bytes() if report.is_file() else None
            if (result.returncode, result.stdout, result.stderr, actual) != (
                    case.exit_code, b"", proc.stderr, wanted):
                errors.append(f"{backend} --output: expected exit {case.exit_code}, stdout=b'', "
                              f"stderr={proc.stderr!r}, file={wanted!r}\n    actual exit "
                              f"{result.returncode}, stdout={result.stdout!r}, "
                              f"stderr={result.stderr!r}, file={actual!r}")
    if outputs[0] != outputs[1]:
        errors.append(f"backend mismatch (exit, stdout, stderr): "
                      f"interpreter={outputs[0]!r}, native={outputs[1]!r}")
    return errors


def run_tests(path):
    archive = getattr(__loader__, "archive", None)
    root = Path(archive or __file__).resolve().parent
    if archive:
        cli = [sys.executable, "-I", str(Path(archive).resolve())]
    else:
        root = root.parent
        cli = [sys.executable, "-E", "-m", "sated"]
    try:
        suites = discover(path)
        with tempfile.TemporaryDirectory(prefix="sated-tests-") as folder:
            work = Path(folder)
            programs = {}
            binaries = {}
            # Detect setup errors before reporting any passing cases.
            for suite in suites:
                key = (suite.source, suite.mode, suite.entry)
                if key in binaries:
                    continue
                if suite.source not in programs:
                    try:
                        programs[suite.source] = load_project(suite.source)
                    except SatedError as exc:
                        raise SuiteError(f"{suite.header}: {exc.render(suite.source)}") from None
                project = programs[suite.source]
                entries = project.stream_entries if suite.mode == "stream" else project.entry_points
                if suite.entry not in entries:
                    raise SuiteError(f"{suite.header}: unknown {suite.mode} {suite.entry!r} in {suite.source}")
                binary = work / f"program-{len(binaries)}"
                built = invoke(cli + ["build", suite.source, suite.entry, "-o", binary], root)
                if built.returncode:
                    raise SuiteError(f"{suite.header}: build failed: "
                                     + built.stderr.decode("utf-8", "replace").strip())
                binaries[key] = binary
            passed = failed = 0
            for suite in suites:
                binary = binaries[suite.source, suite.mode, suite.entry]
                for case in suite.cases:
                    errors = run_case(suite, case, cli, root, binary, work)
                    if errors:
                        failed += 1
                        print(f"FAIL {case.location}: {case.name}", file=sys.stderr)
                        for error in errors:
                            print(f"  {error}", file=sys.stderr)
                    else:
                        passed += 1
                        print(f"PASS {case.location}: {case.name}")
            print(f"{passed} passed, {failed} failed, {passed + failed} cases run")
            return int(bool(failed))
    except (SuiteError, OSError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 2
