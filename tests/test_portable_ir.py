from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sated.checker import load
from sated.modules import load_project
from sated.portable_ir import execute, lower_entry
from sated.runtime import Fault, Limit, Machine, PostconditionFault
from sated.syntax import MAX_INTEGER, SatedError
from test_language import CALL_STRESS

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "examples/portable/inventory.sated"


class PortableIR(unittest.TestCase):
    def test_inventory_in_three_engines(self):
        functions = load_project(INVENTORY)
        fn = functions["reserve"]
        program = lower_entry(functions, fn)
        self.assertEqual(program.functions["reserve"].body.op, "checked_sub")
        self.assertEqual(program.functions["reserve"].body.ty, "u64")
        maximum = MAX_INTEGER["u64"]
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp) / "reserve"
            subprocess.run([sys.executable, "-m", "sated", "build", INVENTORY, "reserve",
                            "-o", native], cwd=ROOT, check=True, capture_output=True)
            for available, requested in product((0, 1, 5, 12, maximum - 1, maximum), repeat=2):
                args = (available, requested)
                run = subprocess.run([native, *map(str, args)], text=True, capture_output=True)
                if requested <= available:
                    expected = available - requested
                    self.assertEqual(Machine(functions).invoke(fn, args), expected)
                    self.assertEqual(execute(program, args), expected)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (0, f"{expected}\n", ""))
                else:
                    with self.assertRaises(Fault) as ast:
                        Machine(functions).invoke(fn, args)
                    with self.assertRaises(Fault) as ir:
                        execute(program, args)
                    self.assertEqual(ir.exception.render(""), ast.exception.render(""))
                    self.assertEqual((run.returncode, run.stderr), (1, ir.exception.render("") + "\n"))
        for bad in ((True, 0), (-1, 0), (1 << 64, 0), (1,)):
            with self.assertRaises(SatedError):
                execute(program, bad)

    def test_integer_boundaries_and_comparisons_at_each_width(self):
        for ty, maximum in MAX_INTEGER.items():
            for symbol, vectors in {
                    "+": [(maximum - 1, 1, maximum), (maximum, 1, f"{ty} overflow")],
                    "-": [(maximum, maximum, 0), (0, 1, f"{ty} underflow")],
                    "*": [(maximum, 0, 0), (maximum, 2, f"{ty} overflow")],
                    "/": [(maximum, 2, maximum // 2), (maximum, 0, "division by zero")],
                    "%": [(maximum, 2, 1), (maximum, 0, "remainder by zero")],
                    "==": [(0, 0, True)], "!=": [(0, 1, True)], "<": [(0, 1, True)],
                    "<=": [(1, 1, True)], ">": [(0, 1, False)], ">=": [(0, 0, True)],
            }.items():
                returns = ty if symbol in ("+", "-", "*", "/", "%") else "bool"
                functions = load(f"fn f(a:{ty},b:{ty})->{returns} {{a {symbol} b}}")
                fn = functions["f"]
                ir = lower_entry(functions, fn)
                for left, right, expected in vectors:
                    with self.subTest(ty=ty, op=symbol, inputs=(left, right)):
                        if isinstance(expected, str):
                            with self.assertRaises(Fault) as exc:
                                execute(ir, [left, right])
                            self.assertEqual(str(exc.exception), expected)
                            self.assertEqual(exc.exception.at, fn.body.at)
                        else:
                            actual = execute(ir, [left, right])
                            self.assertIs(type(actual), type(expected))
                            self.assertEqual(actual, expected)
        for source in MAX_INTEGER:
            for dest, maximum in MAX_INTEGER.items():
                functions = load(f"fn f(x:{source})->{dest} {{ x.{dest} }}")
                ir = lower_entry(functions, functions["f"])
                limit = min(maximum, MAX_INTEGER[source])
                self.assertEqual(execute(ir, [limit]), limit)
                if maximum < MAX_INTEGER[source]:
                    with self.assertRaisesRegex(Fault, f"{dest} overflow"):
                        execute(ir, [maximum + 1])

    def test_control_flow_contract_order_and_budget(self):
        functions = load("""
            fn choose(b:bool)->bool { if b { true || 1/0 == 0 } else { false && 0-1 == 0 } }
            fn first(a:u8,b:u8)->u8 { a }
            fn nested()->u8 { first(0-1, 1/0) }
            fn eager()->u8 { let unused = 1%0; 0 }
            fn overflow(x:u64)->u64 { (x+1u64)-1u64 }
            fn callee(x:u8)->u8 requires x>0; requires 1/x>0; { x }
            fn caller(x:u8)->u8 { callee(x) }
            fn post()->bool ensures result; ensures 1/0==0; { false }
        """ + CALL_STRESS)
        for name, args, expected in [
                ("choose", [False], False), ("choose", [True], True), ("nested", [], "u8 underflow"),
                ("eager", [], "remainder by zero"), ("overflow", [MAX_INTEGER["u64"]], "u64 overflow"),
                ("caller", [0], "precondition failed in callee"), ("caller", [1], 1),
                ("post", [], "postcondition failed in post (result=false)"),
                ("f", [], "function-call budget exhausted")]:
            with self.subTest(name=name, args=args):
                fn = functions[name]
                ir = lower_entry(functions, fn)
                if isinstance(expected, str):
                    with self.assertRaises((Fault, Limit)) as ast:
                        Machine(functions).invoke(fn, args)
                    with self.assertRaises(type(ast.exception)) as lowered:
                        execute(ir, args)
                    self.assertEqual(str(lowered.exception), expected)
                    self.assertEqual(lowered.exception.render("fixture"), ast.exception.render("fixture"))
                    if name == "post":
                        self.assertIsInstance(lowered.exception, PostconditionFault)
                        self.assertIs(lowered.exception.result, False)
                else:
                    self.assertEqual(execute(ir, args), expected)

    def test_imported_symbol_and_unsupported_reachable_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "helper.sated").write_text(
                "fn one()->u64 { 1u64 }\nfn unsupported(x:text)->u16 { x.length }")
            main = root / "main.sated"
            main.write_text('import "helper.sated" as lib;\n'
                            'fn one()->u64 { 2u64 }\n'
                            'fn both()->u64 { let x = lib.one(); one() + x }\n'
                            'fn bad(b:bool)->u16 { if b { 0u16 } else { lib.unsupported("x") } }')
            functions = load_project(main)
            ir = lower_entry(functions, functions["both"])
            self.assertEqual(set(ir.functions), {"both", "one", "helper.sated::one"})
            self.assertEqual(execute(ir, []), 3)
            with self.assertRaisesRegex(SatedError, "portable IR does not support type text") as exc:
                lower_entry(functions, functions["bad"])
            self.assertEqual(exc.exception.at.file, "helper.sated")

        functions = load("fn f(n:u8)->u8 {fold i in n from acc = 0 {acc}}")
        with self.assertRaisesRegex(SatedError, "portable IR does not support fold"):
            lower_entry(functions, functions["f"])
