from itertools import product
from pathlib import Path
import unittest

from sated.modules import load_project
from sated.portable_ir import execute, lower_entry
from sated.runtime import Fault, Machine
from sated.syntax import SatedError
from tools.build_voucher import public_key


class Voucher(unittest.TestCase):
    def test_policy_for_every_state_and_role_combination(self):
        source = Path(__file__).resolve().parents[1] / "examples/portable/voucher.sated"
        functions = load_project(source)
        entry = functions["transition"]
        program = lower_entry(functions, entry)
        for state, issue, issuer, holder in product(range(256), (False, True), (False, True), (False, True)):
            args = (state, issue, issuer, holder)
            allowed = (state == 0 and issue and issuer) or (state == 1 and not issue and holder)
            eligible = issuer if issue else holder
            self.assertEqual(allowed, (state == int(not issue) and eligible))
            # This is the role projection used by the CosmWasm voucher adapter.
            if allowed:
                self.assertEqual(execute(program, [state, issue, eligible, eligible]), state + 1)
            else:
                with self.assertRaisesRegex(Fault, "precondition failed"):
                    execute(program, [state, issue, eligible, eligible])
            for evaluator in (lambda: Machine(functions).invoke(entry, args), lambda: execute(program, args)):
                if allowed:
                    self.assertEqual(evaluator(), state + 1)
                else:
                    with self.assertRaisesRegex(Fault, "precondition failed"):
                        evaluator()

    def test_issuer_public_key_is_canonical_and_full_width(self):
        self.assertEqual(public_key("1" * 31 + "2"), bytes(31) + b"\x01")
        for invalid in ("", "0", "1" * 32, "1" * 33 + "2", "2", "z" * 44):
            with self.subTest(invalid=invalid), self.assertRaises(SatedError):
                public_key(invalid)
