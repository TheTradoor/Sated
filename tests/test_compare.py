from pathlib import Path
import subprocess
import sys
import unittest

from sated.checker import load
from sated.runtime import Fault, Limit, compare
from sated.syntax import SatedError


def comparison(left, right, cap=65536):
    functions = load(left + "\n" + right)
    return compare(functions, functions["a"], functions["b"], cap)


class Compare(unittest.TestCase):
    def test_success_and_joint_exclusions(self):
        result = comparison("fn a(x:bool)->bool requires x; {x}", "fn b(y:bool)->bool requires y; {true}")
        self.assertIn("1 admitted, 1 excluded, 2 total", result)

    def test_admission_mismatch(self):
        with self.assertRaisesRegex(Fault, r"MISMATCH \(0\): a=excluded, b=0"):
            comparison("fn a(x:u8)->u8 requires x != 0; {x}", "fn b(y:u8)->u8 {y}")

    def test_both_trap_and_both_empty_are_failures(self):
        with self.assertRaisesRegex(Fault, "COUNTEREXAMPLE.*division by zero"):
            comparison("fn a()->u8{1/0}", "fn b()->u8{1/0}")
        with self.assertRaisesRegex(Fault, "VACUOUS"):
            comparison("fn a()->u8 requires false; {0}", "fn b()->u8 requires false; {0}")

    def test_signature_and_domain(self):
        for right in ("fn b()->u8{0}", "fn b(y:bool)->u8{0}", "fn b(y:u8)->bool{true}"):
            with self.assertRaisesRegex(SatedError, "matching parameter"):
                comparison("fn a(x:u8)->u8{x}", right)
        with self.assertRaisesRegex(Limit, "INCONCLUSIVE"):
            comparison("fn a(x:u8)->u8{x}", "fn b(y:u8)->u8{0}", cap=255)

    def test_cli_match_and_first_mismatch(self):
        root = Path(__file__).resolve().parents[1]
        cases = [
            (["examples/sensor.sated", "bucket", "bucket_by_remainder"], 0, "256 admitted"),
            (["examples/failures/threshold.sated", "intended", "candidate"], 1,
             "MISMATCH (80): intended=true, candidate=false"),
            (["examples/sensor.sated", "bucket", "nope"], 2, "unknown entry"),
        ]
        for args, status, msg in cases:
            proc = subprocess.run([sys.executable, "-m", "sated", "compare", *args],
                                  cwd=root, capture_output=True, text=True)
            self.assertEqual(proc.returncode, status)
            self.assertIn(msg, proc.stdout + proc.stderr)
