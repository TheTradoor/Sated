import unittest

from sated.checker import load
from sated.move import move_kernel
from sated.portable_ir import lower_entry
from sated.syntax import SatedError


def emit(source):
    functions = load(source)
    return move_kernel(lower_entry(functions, functions["rule"]))


class MovePolicy(unittest.TestCase):
    def test_rejects_unsupported_or_faulting_domains(self):
        for source in (
            "fn rule(s:u8)->u8 {s}",
            "fn rule(s:u8)->u8 requires s<3; {255+s}",
            "fn rule(s:u8)->u8 requires s<2; ensures result==0; {s}",
            "fn rule(s:u8)->u8 requires s<17; {s}",
            "fn rule(s:u8)->u8 requires s<s; {0}",
        ):
            with self.subTest(source=source), self.assertRaisesRegex(SatedError, "sparse"):
                emit(source)

    def test_three_cases_preserve_constants_and_drop_unused_boolean(self):
        text = emit("fn rule(s:u8,unused:bool)->u128 requires s<3; { s.u128 }")
        for state in range(3):
            self.assertIn(f"if (x0 == {state}) {{ return {state} }}", text)
        self.assertIn("abort 1", text)
        self.assertNotIn("&& x1", text)
