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

    def test_bit_set_requires_the_exact_transition_table(self):
        rule = ("fn rule(b:bool,s:u8,a:bool)->u8 authorizes a!=b; "
                "requires s==0 || (s==1 && b) || (s==2 && a); "
                "{ if s==0 { if a {1} else {2} } else {3} }")
        self.assertIn("let role = if (x2)", emit(rule))
        self.assertIn("x1 | role", emit(rule))
        self.assertNotIn(" | role", emit(rule.replace("else {3}", "else {4}")))
        self.assertNotIn(" | role", emit(rule.replace("requires s==0", "requires (s==0 && a)")))
