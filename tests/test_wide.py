from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from sated.__main__ import input_value
from sated.checker import load
from sated.native import emit
from sated.runtime import Fault, Limit, Machine, compare, display, verify
from sated.syntax import SatedError

ROOT = Path(__file__).resolve().parents[1]


class WideTypes(unittest.TestCase):
    def test_source_and_cli_reject_bad_elements_and_lengths(self):
        for ty, body in [
                ("u16", "65536u16"), ("u16", "01u16"), ("u16", "1 + 1u16"),
                ("u16", "true.u16"), ("list<u16>", "[u16: 1]"), ("u8", "1.length"),
                ("u16", "[u16:][true]"), ("u16", "[list<u16>:]"),
                ("bool", "[bool:] == [u8:]"), ("bool", "[bool:] < [bool:]"),
                ("list<u8>", "[u8:" + ",".join(["0"] * 256) + "]")]:
            with self.subTest(body=body), self.assertRaises(SatedError):
                load(f"fn bad()->{ty} {{ {body} }}")
        for s in ("", "1,2", "[,]", "[0,]", "[01]", "[true]", "[ 1]", "[65536]",
                  "[" + ",".join(["0"] * 256) + "]"):
            with self.subTest(s=s), self.assertRaises(SatedError):
                input_value(s, "list<u16>")

    def test_scalar_verification_and_list_domain_status(self):
        defs = load("fn f(x:u16)->u16 {x} fn g(x:list<u16>)->u8{x.length}")
        self.assertIn("65536 admitted", verify(defs, defs["f"]))
        for action in (lambda: verify(defs, defs["g"]), lambda: compare(defs, defs["g"], defs["g"])):
            with self.assertRaisesRegex(Limit, "INCONCLUSIVE"):
                action()
        self.assertEqual(display(input_value("[true,false]", "list<bool>")), "[true,false]")

    def test_word_fold_count_and_budget(self):
        defs = load("fn f(n:u16)->u16 { fold i in n from last = 0u16 { i } }")
        self.assertEqual(Machine(defs).invoke(defs["f"], (4095,)), 4094)
        with self.assertRaises(Limit):
            Machine(defs).invoke(defs["f"], (4096,))


class WideNative(unittest.TestCase):
    source = """
fn choose(a:list<bool>, b:list<bool>, pick:bool)->list<bool> {
    if pick { a } else { b }
}
fn bits(x:bool)->list<bool> ensures result.length == 2; {
    let a = [bool: x, !x];
    choose(a, [bool:], true)
}
fn iter(x:list<u8>)->list<u8> { fold i in 2 from acc = x { if i == 0 {acc} else {[u8:42]} } }
fn equal(a:list<u16>, b:list<u16>)->bool { a == b && !(a != b) }
fn invalid_post()->list<u8> ensures false; { [u8:2] }
fn first()->u8 { [u8: 0 - 1, 1 / 0][99] }
fn nested()->u8 { invalid_post()[0] }
fn narrow(n:u16)->u8 {n.u8}
fn bounds(xs:list<u16>, i:u16)->u16 {xs[i]}
"""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.functions = load(cls.source)
        cls.binaries = {}
        for name, fn in cls.functions.items():
            code = Path(cls.folder.name, name + ".c")
            exe = code.with_suffix("")
            code.write_text(emit(cls.functions, fn))
            subprocess.run([shutil.which("cc") or "cc", "-std=c99", "-O2", "-Wall", "-Wextra",
                            "-Werror", "-pedantic", str(code), "-o", str(exe)], check=True)
            cls.binaries[name] = exe

    def check_pair(self, name, args, code, outcome):
        fn = self.functions[name]
        actual = subprocess.run([self.binaries[name], *args], text=True, capture_output=True)
        self.assertEqual(actual.returncode, code, actual.stderr)
        values = [input_value(s, ty) for s, (_, ty) in zip(args, fn.params)]
        if code:
            with self.assertRaises(Fault) as ctx:
                Machine(self.functions).invoke(fn, values)
            self.assertEqual(str(ctx.exception), outcome)
            self.assertEqual(actual.stderr.strip(), ctx.exception.render("source"))
        else:
            self.assertEqual(display(Machine(self.functions).invoke(fn, values)), outcome)
            self.assertEqual(actual.stdout, outcome + "\n")

    def test_literal_returns_arguments_equality_and_fold(self):
        self.check_pair("bits", ["true"], 0, "[true,false]")
        self.check_pair("choose", ["[true]", "[]", "false"], 0, "[]")
        self.check_pair("iter", ["[1,2,3]"], 0, "[42]")
        for a,b,result in [("[]", "[]", "true"), ("[0]", "[]", "false"),
                           ("[65535,0]", "[0,65535]", "false"), ("[256]", "[256]", "true")]:
            self.check_pair("equal", [a,b], 0, result)

    def test_fault_order_location_and_cast(self):
        self.check_pair("first", [], 1, "u8 underflow")
        self.check_pair("nested", [], 1, "postcondition failed in invalid_post")
        self.check_pair("narrow", ["256"], 1, "u8 overflow")
        self.check_pair("narrow", ["255"], 0, "255")

    def test_native_argument_parsing_limits(self):
        for s in ("[0,]", "[,0]", "[ ]", "[0]0", "[false]", "[65536]", "[00]", "[+1]",
                  "[" + ",".join(["1"] * 256) + "]"):
            proc = subprocess.run([self.binaries["bounds"], s, "0"], capture_output=True)
            self.assertEqual(proc.returncode, 2, s)
        for ty, args in [("bool", ["[1]", "[]", "true"]), ("bool", ["[TRUE]", "[]", "true"])]:
            self.assertRaises(SatedError, input_value, args[0], f"list<{ty}>")
            self.assertEqual(subprocess.run([self.binaries["choose"], *args], capture_output=True).returncode, 2)
        self.check_pair("bounds", ["[" + ",".join(["65535"] * 255) + "]", "254"], 0, "65535")
        self.check_pair("bounds", ["[]", "0"], 1, "list index out of bounds")
