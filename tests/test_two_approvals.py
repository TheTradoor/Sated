from itertools import product
from pathlib import Path
import unittest

from sated.modules import load_project
from sated.portable_ir import execute, lower_entry
from sated.runtime import Fault, Machine


class TwoApprovals(unittest.TestCase):
    def test_every_typed_call_matches_the_trace_relation(self):
        functions = load_project(
            Path(__file__).resolve().parents[1] / "examples/portable/release.sated"
        )
        entry = functions["approve"]
        program = lower_entry(functions, entry)
        steps = {(0, True, False): 1, (0, False, True): 2, (1, False, True): 3, (2, True, False): 3}
        for call in product(range(256), [False, True], [False, True]):
            with self.subTest(call=call):
                for evaluate in (
                    lambda: execute(program, call),
                    lambda: Machine(functions).invoke(entry, call),
                ):
                    if call in steps:
                        self.assertEqual(evaluate(), steps[call])
                    else:
                        with self.assertRaises(Fault):
                            evaluate()
