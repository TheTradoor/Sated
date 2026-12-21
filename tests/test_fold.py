"""Executable language and native regressions for bounded iteration."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from sated.checker import load
from sated.runtime import Fault, Limit, Machine, compare, verify
from sated.syntax import SatedError

ROOT = Path(__file__).resolve().parents[1]


def run(source, *args):
    functions = load(source)
    return Machine(functions).invoke(functions["f"], args)


class Fold(unittest.TestCase):
    def test_count_zero_and_seed_order(self):
        self.assertEqual(run("fn f()->u8 {fold i in 0 from a = 5 {1 / 0}}"), 5)
        with self.assertRaisesRegex(Fault, "overflow"):
            run("fn f()->u8 {fold i in 0 from a = 255 + 1 {a}}")
        with self.assertRaisesRegex(Fault, "division by zero"):
            run("fn f()->u8 {fold i in 1 / 0 from a = 0 - 1 {a}}")

    def test_count_and_initial_are_evaluated_once(self):
        src = """fn bound()->u8{3} fn seed()->u8{2}
                 fn f()->u8{fold i in bound() from a = seed() {a + i}}"""
        defs = load(src)
        m = Machine(defs)
        m.remaining = 6  # f, bound, seed, then three iterations.
        self.assertEqual(m.invoke(defs["f"], []), 5)
        self.assertEqual(m.remaining, 0)

    def test_index_and_scopes(self):
        self.assertEqual(run("fn f(x:u8)->u8{fold i in x from a = 0 {a + i}}", 4), 6)
        for src, error in [
            ("fn f()->u8{fold i in false from a = 0 {a}}", "expected an unsigned integer"),
            ("fn f()->bool{fold i in 0 from a = true {i}}", "expected bool"),
            ("fn f(i:u8)->u8{fold i in 1 from a = 0 {a}}", "duplicate binding"),
            ("fn f()->u8{fold i in 1 from i = 0 {i}}", "duplicate binding"),
            ("fn f()->u8{let x = fold i in 1 from a = 0 {a}; i}", "unknown value"),
            ("fn f()->u8{fold i in 3 from a = i {a}}", "unknown value"),
        ]:
            with self.subTest(src=src), self.assertRaisesRegex(SatedError, error):
                load(src)

    def test_contextual_keywords_preserve_identifiers(self):
        src = """fn fold(from:u8)->u8{from} fn f(in:u8)->u8{
                   let fold = fold(in); fold i in fold from a = fold {a}}"""
        self.assertEqual(run(src, 5), 5)

    def test_shared_fuel_and_first_fault(self):
        nested = "fn f(n:u8)->u8{fold i in n from a = 0 {fold j in n from b = a {b}}}"
        self.assertEqual(run(nested, 63), 0)
        with self.assertRaisesRegex(Limit, "execution budget exhausted at fold"):
            run(nested, 64)
        defs = load(nested)
        with self.assertRaisesRegex(Limit, r"INCONCLUSIVE f\(n=64\)"):
            verify(defs, defs["f"])
        with self.assertRaisesRegex(Fault, "division by zero"):
            run("fn f()->u8{fold i in 255 from a = 0 {if i == 1 {1 / 0} else {a + i}}}")

    def test_contracts_and_compare(self):
        src = """fn f(n:u8)->bool
                 ensures result == (fold j in n from a = false {!a});
                 { fold i in n from flag = false { !flag } }
                 fn g(n:u8)->bool { n % 2 == 1 }"""
        defs = load(src)
        self.assertIn("256 admitted", compare(defs, defs["f"], defs["g"]))
        with self.assertRaisesRegex(SatedError, "function calls are only allowed"):
            load("fn h()->bool{true} fn f()->u8 requires fold i in 0 from a = true {h()}; {0}")

    def test_calendar_matches_independent_formula_for_every_byte(self):
        defs = load((ROOT / "examples/schedule.sated").read_text())
        for days in range(256):
            self.assertEqual(Machine(defs).invoke(defs["workdays"], [days]),
                             (days // 7) * 5 + min(days % 7, 5))

    @unittest.skipUnless(shutil.which("cc"), "requires cc")
    def test_native_cli_limits_faults_and_boolean_results(self):
        cases = [("fn f(n:u8)->u8{fold i in n from a = 0 {fold j in n from b = a {b}}}", "64", 3,
                  "execution budget exhausted at fold"),
                 ("fn f(n:u8)->u8{fold i in n from a = 255 {a + 1}}", "1", 1, "u8 overflow"),
                 ("fn f(n:u8)->bool{fold i in n from a = false {!a}}", "255", 0, "true")]
        fixed = "fn f(n:u128)->u8{fold i in n from a = 2 {if a > 0 {a - 1} else {a}}}"
        later = ("fn id(x:u8)->u8{x} fn f(n:u64)->u8{"
                 "let v = fold i in n from a = 0 {if a > 0 {a - 1} else {a}}; id(v)}")
        cases.extend([
            (fixed.replace("a > 0", "a > 0 && n > 0u128"), "4096", 3, "execution budget exhausted at fold"),
            ("fn f(n:u8)->u8{fold i in n from a = 0 {if a > 0 || i == 2 {a + 1} else {a}}}",
             "4", 0, "2"),
            ("fn f(n:u8)->u8{fold i in n from a = 0 {if a > 0 && 1 / a > 0 {1} else {a}}}",
             "4", 0, "0"),
            (fixed, "4095", 0, "0"),
            (fixed, "4096", 3, "execution budget exhausted at fold"),
            (fixed, str((1 << 128) - 1), 3, "execution budget exhausted at fold"),
            (later, "4094", 0, "0"),
            (later, "4095", 3, "function-call budget exhausted"),
            ("fn f(n:u8)->u8{fold i in n from a = 0 {if i == 2 {a + 1} else {a}}}", "4", 0, "1"),
            ("fn gate()->bool{false} fn f(n:u64)->u8{fold i in n from a = 0 {if gate() {1} else {a}}}",
             "2048", 3, "function-call budget exhausted"),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp, "program.sated")
            binary = Path(tmp, "program")
            for source, value, status, expected in cases:
                p.write_text(source)
                subprocess.run([sys.executable, "-m", "sated", "build", p, "f", "-o", binary],
                               cwd=ROOT, check=True, capture_output=True)
                for command in ([binary, value], [sys.executable, "-m", "sated", "run", p, "f", value]):
                    proc = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual(proc.returncode, status)
                    self.assertIn(expected, proc.stdout + proc.stderr)
