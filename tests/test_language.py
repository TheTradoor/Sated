import unittest

from sated.checker import load
from sated.runtime import Fault, Limit, Machine, verify
from sated.syntax import SatedError


def execute(source, *args, name="f"):
    defs = load(source)
    return Machine(defs).invoke(defs[name], args)


def function(body, ty="u8", params=""):
    return f"fn f({params}) -> {ty} {{ {body} }}"


class SyntaxAndTypes(unittest.TestCase):
    def rejects(self, source, message):
        with self.assertRaisesRegex(SatedError, message):
            load(source)

    def test_comments_locations_and_eof(self):
        with self.assertRaises(SatedError) as caught:
            load("// hello 🙂\nfn f() -> u8 {\n  missing\n}")
        self.assertEqual((caught.exception.at.line, caught.exception.at.column), (3, 3))
        self.rejects("fn f() -> u8 {", "expected a name")

    def test_lexical_rules(self):
        for expr in ("@", "é", "_hidden?", "1e2", "0x10", "true & false"):
            with self.subTest(expr=expr), self.assertRaises(SatedError):
                load(function(expr))
        for num in ("00", "012", "256", "9" * 5000):
            self.rejects(function(num), "decimal u8")
        self.assertEqual(execute(function("255")), 255)

    def test_malformed_modules(self):
        examples = [
            ("", "at least one"), ("fn if() -> u8 {1}", "expected a name"),
            ("fn f(x:u8,) -> u8 {x}", "expected a name"),
            ("fn f() -> u32 {0}", "expected a type"),
            ("fn f() -> u8 {let x = 2 x}", "expected ';'"),
            (function("0") + function("1"), "duplicate function"),
            (function("0") + " junk", "expected 'fn'"),
            ("fn f() -> u8 ensures true; requires true; {1}", "expected"),
        ]
        for source, msg in examples:
            with self.subTest(source=source):
                self.rejects(source, msg)

    def test_types_even_in_unselected_code(self):
        for body, ty in [("if true { 1 } else { false }", "u8"), ("!1", "bool"),
                         ("true + 1", "u8"), ("1 == true", "bool"), ("true < false", "bool"),
                         ("if 1 { 1 } else { 0 }", "u8"), ("2", "bool"), ("1 && 2", "bool")]:
            with self.subTest(body=body):
                self.rejects(function(body, ty), "expected")

    def test_names_and_scopes(self):
        checks = [
            (function("result"), "unknown value"), (function("missing()"), "unknown function"),
            (function("x", params="x:u8,x:u8"), "duplicate binding"),
            (function("let x = x; x"), "unknown value"),
            (function("let x = 1; x", params="x:u8"), "duplicate binding"),
            ("fn f()->u8 requires result == 1; { 1 }", "unknown value"),
            ("fn f()->u8 ensures result == x; { let x = 1; x }", "unknown value"),
            ("fn f()->u8 requires f() == 1; {1}", "only allowed"),
            ("fn f()->u8 ensures 1; {0}", "expected bool"),
            ("fn f()->u8 requires 1; {0}", "expected bool"),
        ]
        for source, msg in checks:
            with self.subTest(source=source):
                self.rejects(source, msg)

    def test_forward_calls_and_arity(self):
        suffix = "fn g(x:u8)->u8{x}"
        self.assertEqual(execute(function("g(8)") + suffix), 8)
        self.rejects(function("g()") + suffix, "expects 1")
        self.rejects(function("g(false)") + suffix, "expected u8")

    def test_call_graph_and_depth(self):
        self.rejects(function("f()"), "recursive call cycle")
        self.rejects(function("g()") + "fn g()->u8{f()}", "recursive call cycle")
        def chain(length):
            return " ".join(f"fn f{i}()->u8{{f{i+1}()}}" for i in range(length-1)) + f" fn f{length-1}()->u8{{0}}"
        self.assertEqual(execute(chain(8), name="f0"), 0)
        self.rejects(chain(9), "call chain")
        self.rejects(function("+" .join(["1"] * 40)), "tree exceeds")
        self.rejects(function("(" * 40 + "0" + ")" * 40), "nesting exceeds")

    def test_module_and_param_limits(self):
        self.rejects("//" + "x"*131071, "source exceeds")
        self.rejects(" ".join(f"fn f{i}()->u8{{0}}" for i in range(129)), "128 functions")
        self.rejects(function("0", params=",".join(f"x{i}:u8" for i in range(17))), "16 parameters")


class Semantics(unittest.TestCase):
    def test_precedence_and_associativity(self):
        for expr, value in [("1 + 2 * 3", 7), ("(1 + 2) * 3", 9), ("8 - 3 - 2", 3),
                            ("25 / 4 % 3", 0), ("5 % 3", 2)]:
            self.assertEqual(execute(function(expr)), value)
        self.assertIs(execute(function("false || !false && 2 + 1 == 3", "bool")), True)

    def test_lazy_paths(self):
        for expr, ty, expected in [
            ("if true { 4 } else { 1 / 0 }", "u8", 4),
            ("false && 1 % 0 == 0", "bool", False),
            ("true || 255 + 1 == 0", "bool", True),
        ]:
            self.assertEqual(execute(function(expr, ty)), expected)

    def test_checked_arithmetic(self):
        for expr, msg in [("255 + 1", "overflow"), ("0 - 1", "underflow"),
                          ("16 * 16", "overflow"), ("0 / 0", "division by zero"),
                          ("0 % 0", "remainder by zero")]:
            with self.assertRaisesRegex(Fault, msg):
                execute(function(expr))

    def test_calls_and_operands_evaluate_left_first(self):
        with self.assertRaisesRegex(Fault, "underflow"):
            execute(function("g(0 - 1, 1 / 0)") + "fn g(a:u8,b:u8)->u8{a}")
        with self.assertRaisesRegex(Fault, "division by zero"):
            execute(function("(1 / 0) + (0 - 1)"))

    def test_entry_callee_and_postconditions(self):
        with self.assertRaisesRegex(Fault, "precondition failed in f"):
            execute("fn f()->u8 requires false; {0}")
        with self.assertRaisesRegex(Fault, "postcondition failed in g"):
            execute(function("g()") + "fn g()->u8 ensures false; {1}")
        source = "fn g(x:u8)->u8 requires x > 0; {x} fn f(y:u8)->u8{g(y)}"
        defs = load(source)
        with self.assertRaisesRegex(Fault, r"f\(y=0\).*precondition failed in g"):
            verify(defs, defs["f"])

    def test_verify_pass_vacuous_and_witness(self):
        defs = load("fn f(flag:bool)->bool requires flag; ensures result; {flag}")
        self.assertEqual(verify(defs, defs["f"]), "PASS f: 1 admitted, 1 excluded, 2 total")
        defs = load("fn f()->u8 requires false; {0}")
        with self.assertRaisesRegex(Fault, "VACUOUS"):
            verify(defs, defs["f"])
        defs = load("fn f(a:bool)->bool ensures result; {a}")
        with self.assertRaisesRegex(Fault, r"f\(a=false\).*result=false"):
            verify(defs, defs["f"])

    def test_precondition_fault_is_a_witness(self):
        defs = load("fn f(x:u8)->u8 requires 1 / x > 0; {0}")
        with self.assertRaisesRegex(Fault, r"COUNTEREXAMPLE f\(x=0\): division by zero"):
            verify(defs, defs["f"])

    def test_domain_limit_and_unit_tuple(self):
        defs = load(function("0", params="a:u8,b:bool"))
        with self.assertRaisesRegex(Limit, "512 inputs"):
            verify(defs, defs["f"], 511)
        self.assertIn("512 admitted", verify(defs, defs["f"], 512))
        defs = load(function("0"))
        self.assertIn("1 admitted", verify(defs, defs["f"]))

    def test_call_budget(self):
        defs = load(CALL_STRESS)
        with self.assertRaisesRegex(Limit, "INCONCLUSIVE.*budget"):
            verify(defs, defs["f"])


# An acyclic call tree can still do substantial work.
CALL_STRESS = "fn a()->u8{0} " + " ".join(
    f"fn {name}()->u8{{" + " ".join(f"let x{i} = {callee}();" for i in range(8)) + "0}"
    for name, callee in zip("bcdef", "abcde")
)
