"""Compare every vault input with a separately written oracle and the C backend."""
import ctypes as ct
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from sated.checker import load
from sated.native import emit
from sated.runtime import CALL_BUDGET, Fault, Machine

ROOT = Path(__file__).resolve().parents[1]
CC = shutil.which("cc")


class Context(ct.Structure):
    _fields_ = [("remaining", ct.c_int), ("status", ct.c_int), ("line", ct.c_int),
                ("column", ct.c_int), ("message", ct.c_char_p), ("result", ct.c_int),
                ("boolean", ct.c_int), ("file", ct.c_char_p)]


class NativeModule:
    def __init__(self, folder, source, entry):
        self.functions = load(source)
        c = Path(folder, "module.c")
        code = emit(self.functions, self.functions[entry])
        # Refuse to call generated C if its context no longer matches this FFI binding.
        layout = ["#include <stddef.h>", "size_t ctx_size(void) { return sizeof(SatedContext); }"]
        for field, _ in Context._fields_:
            layout.append(f"size_t ctx_offset_{field}(void) {{ return offsetof(SatedContext, {field}); }}")
        c.write_text(code + "\n".join(layout), encoding="utf-8")
        shared = Path(folder, "module.so")
        subprocess.run([CC, "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-fPIC", "-shared", str(c), "-o", str(shared)], check=True)
        lib = ct.CDLL(str(shared))
        for symbol, expected in [("ctx_size", ct.sizeof(Context)),
                                 *((f"ctx_offset_{field}", getattr(Context, field).offset)
                                   for field, _ in Context._fields_)]:
            read_layout = getattr(lib, symbol)
            read_layout.restype = ct.c_size_t
            if read_layout() != expected:
                raise AssertionError(f"native context ABI mismatch at {symbol}")
        self.native = {}
        for name, fn in self.functions.items():
            implementation = getattr(lib, f"sated_fn_{name}")
            implementation.argtypes = [ct.POINTER(Context)] + [ct.c_int] * len(fn.params)
            implementation.restype = ct.c_int
            self.native[name] = implementation

    def outputs(self, name, args):
        ctx = Context(remaining=CALL_BUDGET)
        value = self.native[name](ct.byref(ctx), *args)
        if ctx.status:
            msg = ctx.message.decode()
            if ctx.status == 4:
                got = ("true" if ctx.result else "false") if ctx.boolean else str(ctx.result)
                msg += f" (result={got})"
            compiled = (msg, ctx.line, ctx.column)
        else:
            compiled = value
        try:
            interpreted = Machine(self.functions).invoke(self.functions[name], args)
        except Fault as exc:
            interpreted = (str(exc), exc.at.line, exc.at.column)
        return compiled, interpreted


@unittest.skipUnless(CC, "requires cc")
class Differential(unittest.TestCase):
    def test_vault_full_domain_against_balance_oracle(self):
        with tempfile.TemporaryDirectory() as folder:
            module = NativeModule(folder, (ROOT / "examples/vault.sated").read_text(), "withdraw")
            admitted = excluded = 0
            for balance in range(256):
                for amount in range(256):
                    actual, reference = module.outputs("withdraw", (balance, amount))
                    self.assertEqual(actual, reference, (balance, amount))
                    if 1 <= amount <= balance:
                        admitted += 1
                        self.assertEqual(actual, balance - amount)
                    else:
                        excluded += 1
                        self.assertEqual(actual[0], "precondition failed in withdraw")
            self.assertEqual((admitted, excluded), (32640, 32896))

    def test_all_operators_on_boundaries(self):
        operations = {
            "add": ("+", int.__add__), "sub": ("-", int.__sub__), "mul": ("*", int.__mul__),
            "div": ("/", int.__floordiv__), "rem": ("%", int.__mod__), "less": ("<", int.__lt__),
            "le": ("<=", int.__le__), "gt": (">", int.__gt__), "ge": (">=", int.__ge__),
            "eq": ("==", int.__eq__), "ne": ("!=", int.__ne__),
        }
        source = "\n".join(f"fn {name}(a:u8,b:u8)->{'u8' if i<5 else 'bool'}{{a {op} b}}"
                           for i, (name, (op, _)) in enumerate(operations.items()))
        with tempfile.TemporaryDirectory() as folder:
            module = NativeModule(folder, source, "add")
            for name, (op, oracle) in operations.items():
                for a in (0, 1, 2, 15, 16, 127, 128, 254, 255):
                    for b in (0, 1, 2, 15, 16, 127, 128, 254, 255):
                        native, interp = module.outputs(name, (a, b))
                        self.assertEqual(native, interp, (op, a, b))
                        if b == 0 and op in ("/", "%"):
                            self.assertEqual(native[0], "division by zero" if op == "/" else "remainder by zero")
                        else:
                            n = oracle(a, b)
                            if 0 <= n <= 255:
                                self.assertEqual(native, n)
                            else:
                                self.assertEqual(native[0], "u8 underflow" if n < 0 else "u8 overflow")

    def test_branch_order_nested_calls_and_multiple_contracts(self):
        source = """
        fn guarded(x:u8)->bool requires x != 0; { 4 / x > 0 }
        fn lazy(x:u8)->bool ensures result == (x <= 4);
        { let a = x == 0 || guarded(x); let b = x != 0 && guarded(x);
          if x == 0 { a } else { b } }
        fn bad(v:bool)->bool ensures result; {!v}
        fn precedence()->u8 { guarded_pair(0 - 1, 1 / 0) }
        fn guarded_pair(a:u8,b:u8)->u8 {a+b}
        fn first(x:u8)->u8 requires x > 0; requires 3 / x > 0; {0}
        fn broken()->bool {false && 1 / 0 == 0}
        """
        with tempfile.TemporaryDirectory() as folder:
            module = NativeModule(folder, source, "lazy")
            for n in range(256):
                self.assertEqual(module.outputs("lazy", (n,)), (n <= 4, n <= 4))
            for name, args, expected in [("bad", (True,), "postcondition failed in bad (result=false)"),
                                         ("precedence", (), "u8 underflow"),
                                         ("first", (0,), "precondition failed in first")]:
                native, interp = module.outputs(name, args)
                self.assertEqual(native, interp)
                self.assertEqual(native[0], expected)
            self.assertEqual(module.outputs("broken", ()), (False, False))
