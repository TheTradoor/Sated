import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sated.__main__ import input_value
from sated.checker import load
from sated.native import emit
from sated.runtime import Fault, Limit, Machine, display, verify
from sated.syntax import SatedError

ROOT = Path(__file__).resolve().parents[1]


class TextValues(unittest.TestCase):
    def test_string_grammar_and_limits(self):
        for literal in (r'"\q"', '"unclosed', '"a\nb"', r'"\ud800"', r'"\udc00"'):
            with self.subTest(literal=literal), self.assertRaises(SatedError):
                load('fn f()->text {' + literal + '}')
        for text in ("", "漢", "e\u0301", "\x00"):
            self.assertEqual(input_value(text, "text"), text)
        self.assertEqual(len(input_value("é"*32767 + "A", "text").encode()), 65535)
        with self.assertRaisesRegex(SatedError, "65535"):
            input_value("é"*32768, "text")

    def test_schema_type_errors(self):
        for src in (
            'record R(x:u16,x:text) fn f()->u8{0}',
            'record R(x:R) fn f()->u8{0}', 'variant V(is_ok:u8) fn f()->u8{0}',
            'record R(x:u16) fn f()->R{R(true)}',
            'variant V(ok:u16) fn f()->V{V.err(5u16)}',
            'variant V(ok:u16) fn f()->V{V.ok(false)}',
            'record R(x:u16) fn f(a:R)->text{a.missing}',
            'record R(x:u16) record S(x:u16) fn f()->bool{R(1u16) == S(1u16)}',
            'fn f(t:text)->bool {t.contains(true)}',
        ):
            with self.subTest(src=src), self.assertRaises(SatedError):
                load(src)

    def test_cli_error_input_and_unsupported_domains(self):
        module = load('record R(x:text) fn f(t:text)->R{R(t)} fn g(a:R)->text{a.x}')
        for fn in module.values():
            with self.assertRaisesRegex(Limit, "INCONCLUSIVE"):
                verify(module, fn)
        with self.assertRaisesRegex(SatedError, "from a Sated function"):
            emit(module, module["g"])
        with self.assertRaisesRegex(SatedError, "from a Sated function"):
            input_value("{}", "R")


class NativeText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name)
        cls.source = cls.folder / "checks.sated"
        cls.source.write_text(r'''
record Info(label: text, wide: u16, flag: bool)
variant Value(ok: Info, err: text)
fn echo(x:text)->text{x}
fn literal()->text{"a\u0000\t\n\"\\\ud83e\udd8a"}
fn pieces(x:text,d:text)->Value {
    if x.contains(d) { Value.ok(Info(x.before(d), x.after(d).length, true)) }
    else { Value.err(x) }
}
fn same(x:text,y:text)->bool { pieces(x,",") == pieces(y,",") }
fn bad()->text { Value.ok(Info("",0u16,false)).err }
fn number(x:text)->u16{x.to_u16}
fn use_record(r:Info)->text { r.label }
fn through_record(t:text)->text {use_record(Info(t,1u16,false))}
fn select(t:text)->text { fold i in 2 from s=t { if i == 0 { s } else { s.after("é") } } }
fn bad_contract()->text ensures false; {"✓"}
''',encoding="utf-8")
        cls.functions = load(cls.source.read_text())
        for name, fn in cls.functions.items():
            if name == "use_record":
                continue
            cfile = cls.folder / (name+".c")
            cfile.write_text(emit(cls.functions, fn))
            subprocess.run(["cc","-std=c99","-O2","-Wall","-Wextra","-Werror","-pedantic",
                            cfile,"-o",cls.folder/name],check=True)

    def pair(self, name, args, expected, fault=False):
        native = subprocess.run([self.folder/name, *args], capture_output=True)
        fn = self.functions[name]
        if fault:
            with self.assertRaises(Fault) as raised:
                Machine(self.functions).invoke(fn, args)
            self.assertEqual(str(raised.exception), expected)
            self.assertEqual(native.returncode, 1)
            self.assertEqual(native.stderr.decode().strip(), raised.exception.render("source"))
        else:
            value = Machine(self.functions).invoke(fn, args)
            self.assertEqual(value, expected)
            self.assertEqual((native.returncode, native.stdout, native.stderr),
                             (0, (display(value)+"\n").encode(), b""))

    def test_literals_unicode_fields_and_value_equality(self):
        self.pair("literal", [], 'a\x00\t\n"\\🦊')
        self.pair("pieces", ["名字李xx李é","李"], {"ok":{"label":"名字","wide":4,"flag":True}})
        self.pair("pieces", ["x","李"], {"err":"x"})
        for args, expected in [(["a,1","a,9"],True),(["a","b"],False),
                               (["é","e\u0301"],False),(["a,","a"],False)]:
            self.pair("same",args,expected)
        self.pair("through_record",["a,b"],"a,b")
        self.pair("select",["aé李"],"李")
        self.pair("echo",['a\x01\t\b\n\f\r"\\中'],'a\x01\t\b\n\f\r"\\中')

    def test_faults(self):
        self.pair("bad",[],"inactive variant alternative err",True)
        self.pair("bad_contract",[],"postcondition failed in bad_contract",True)
        self.pair("number",["65535"],65535)
        self.pair("number",["65536"],"text is not a canonical u16",True)
        for sep in ("","éé"):
            self.pair("pieces",["a",sep],"delimiter must be one Unicode scalar",True)

    def test_raw_input_at_both_public_entry_points(self):
        for raw, expected in [(b"\xed\xa0\x80", b"expected valid UTF-8"),
                              (b"\xf0\x9f\xa6", b"expected valid UTF-8"),
                              (b"x"*65536,b"65535 UTF-8 bytes")]:
            for cmd in ([self.folder/"echo"],[sys.executable,"-m","sated","run",self.source,"echo"]):
                proc = subprocess.run([*cmd,raw],capture_output=True,cwd=ROOT)
                self.assertEqual(proc.returncode,2,proc.stderr[:256])
                self.assertIn(expected,proc.stderr)
                self.assertEqual(proc.stdout,b"")
        self.pair("echo",["x"*65535],"x"*65535)

    def test_typed_errors_are_values(self):
        example = ROOT/"examples/attendance_row.sated"
        for raw, expected in [("José,260",{"ok":{"name":"José","count":260}}),
                              ("José,65536",{"err":{"row":7,"field":"count","code":"invalid_u16"}}),
                              (",1",{"err":{"row":7,"field":"name","code":"empty_name"}})]:
            proc = subprocess.run([sys.executable,"-m","sated","run",example,"read_row",raw,"7"],
                                  capture_output=True,cwd=ROOT)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual(json.loads(proc.stdout),expected)
