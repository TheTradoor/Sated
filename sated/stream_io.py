"""The explicit process boundary for Sated line streams."""
from contextlib import nullcontext
import os
import stat
import sys
import tempfile

from .runtime import Fault, Limit, Machine, display
from .syntax import MAX_TEXT_BYTES


class StreamError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def reduce_input(functions, stream, source):
    row = 0
    try:
        state = Machine(functions).invoke(functions[stream.initial.text], [])
        while True:
            try:
                raw = source.readline(MAX_TEXT_BYTES + 3)
            except OSError:
                raise StreamError(2, "input: read failed") from None
            if not raw:
                return state
            row += 1
            if row > 65535:
                raise StreamError(2, f"input: row {row}: too_many_rows")
            if raw.endswith(b"\n"):
                raw = raw[:-1].removesuffix(b"\r")
            if len(raw) > MAX_TEXT_BYTES:
                raise StreamError(2, f"input: row {row}: line_too_long")
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise StreamError(2, f"input: row {row}: invalid_utf8") from None
            result = Machine(functions).invoke(functions[stream.step.text], [state, line, row])
            if "err" in result:
                raise StreamError(1, display(result))
            state = result["ok"]
    except (Fault, Limit) as error:
        raise StreamError(3 if isinstance(error, Limit) else 1,
                          f"row {row}: {error.render('source')}") from None


def write_result(output, value, input_stat):
    data = (display(value) + "\n").encode("utf-8")
    if output == "-":
        try:
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
        except OSError:
            # Python flushes stdout again at shutdown. Preserve the I/O failure status.
            with open(os.devnull, "wb") as sink:
                os.dup2(sink.fileno(), sys.stdout.fileno())
            raise
        return
    try:
        existing = os.lstat(output)
    except FileNotFoundError:
        existing = None
    if existing and (not stat.S_ISREG(existing.st_mode) or os.path.samestat(existing, input_stat)):
        raise StreamError(2, "output: unsafe destination")
    fd, name = tempfile.mkstemp(dir=os.path.dirname(output) or ".", prefix=".sated-report-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(name, output)
    except BaseException:
        os.unlink(name)
        raise


def process(functions, stream, input_name, output):
    try:
        handle = nullcontext(sys.stdin.buffer) if input_name == "-" else open(input_name, "rb")
    except OSError:
        raise StreamError(2, "input: cannot open file") from None
    try:
        with handle as source:
            input_stat = os.fstat(source.fileno())
            value = reduce_input(functions, stream, source)
    except OSError:
        raise StreamError(2, "input: read failed") from None
    try:
        write_result(output, value, input_stat)
    except OSError:
        raise StreamError(2, "output: write failed") from None
