"""Exercise the public proof command, its replay artifact and negative controls."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SHIPPING = ROOT / "examples/shipping.sated"


class ScalarProofs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        (self.work / "lean-toolchain").write_bytes((ROOT / "lean-toolchain").read_bytes())

    def command(self, *arguments, code=0, env=None, timeout=45):
        result = subprocess.run([sys.executable, "-m", "sated", *map(str, arguments)], cwd=ROOT,
                                env=env, capture_output=True, text=True, timeout=timeout)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout if code == 0 else result.stderr

    def example(self, text):
        path = self.work / "sample.sated"
        path.write_text(text, encoding="utf-8")
        return path

    def test_shipment_full_domain_and_independent_replay(self):
        self.assertIn("4,294,967,296", self.command("prove", SHIPPING, "after_shipment",
                                                  "--witness", "120", "35"))
        self.assertIn("INCONCLUSIVE", self.command("verify", SHIPPING, "after_shipment", code=3))
        self.assertEqual(self.command("run", SHIPPING, "after_shipment", "120", "35"), "85\n")
        proof = self.command("prove", SHIPPING, "after_shipment", "--emit-lean")
        file = self.work / "Shipping.lean"
        file.write_text(proof, encoding="utf-8")
        replay = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", str(file)], cwd=self.work,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)
        self.assertIn("'SatedProof.all_inputs'", replay.stdout)
        binary = self.work / "ship"
        self.command("build", SHIPPING, "after_shipment", "-o", binary)
        for hand, order, expected in [(120, 35, 85), (65535, 65535, 0), (65535, 0, 65535)]:
            self.assertEqual(subprocess.check_output([binary, str(hand), str(order)], text=True),
                             f"{expected}\n")

    def test_branches_short_circuit_casts_and_import(self):
        path = self.example("""
fn choose(x:u16, add:bool)->u16
    ensures if add && x < 65535u16 { result > x } else { result == x };
{ let room = x < 65535u16; if add && room { x + 1u16 } else { x } }
fn narrow(x:u16)->u8 requires x <= 255u16; ensures result.u16 == x; { x.u8 }
fn guarded(x:u8)->bool ensures result; { x == 255 || x + 1 > x }
fn eq(a:bool,b:bool)->bool ensures result != (a == b); { a != b }
fn gated(x:u8)->u8 requires x < 255; requires x+1 > x; { x }
fn constant()->u16 ensures result == 50u16; { 50u16 }
""")
        wrapper = self.work / "entry.sated"
        wrapper.write_text('import "sample.sated" as lib; fn root()->u8{0}')
        self.assertIn("PROVED choose", self.command("prove", wrapper, "lib.choose"))
        for fn in ("narrow", "guarded", "eq", "gated", "constant"):
            with self.subTest(fn=fn):
                self.assertIn("PROVED", self.command("prove", path, fn))

    def test_faults_away_from_witness_block_proof(self):
        path = self.example("""
fn unsafe_pre(x:u8)->u8 requires x + 1 > x; { x }
fn unused(x:u8)->u8 { let unused = x + 1; x }
fn underflow(x:u16)->u16 { 0u16 - x }
fn overflow_post(x:u8)->u8 ensures result + 1 > x; { x }
fn narrow(x:u16)->u8 { x.u8 }
fn wrong(x:u16)->u16 ensures result == x; { if x == 1u16 {0u16} else {x} }
""")
        for name in ("unsafe_pre", "unused", "underflow", "overflow_post", "narrow", "wrong"):
            with self.subTest(name=name):
                self.assertIn("INCONCLUSIVE", self.command("prove", path, name, code=3))
        self.assertIn("COUNTEREXAMPLE wrong(1)", self.command("prove", path, "wrong",
                                                             "--witness", "1", code=1))

    def test_admission_and_unsupported_syntax(self):
        path = self.example("""
fn positive(n:u8)->u8 requires n > 0; ensures result == n; { n }
fn impossible(n:u8)->u8 requires n < 0; { n }
fn square(n:u8)->u8 {n*n}
fn length(n:text)->u16 {n.length}
fn call(n:u8)->u8 {positive(n)}
""")
        self.assertIn("witness is excluded", self.command("prove", path, "positive", code=3))
        self.assertIn("PROVED", self.command("prove", path, "positive", "--witness", "1"))
        self.assertIn("precondition failed in positive", self.command("prove", path, "call", code=1))
        self.assertIn("PROVED length", self.command("prove", path, "length"))
        for fn in ("impossible", "square"):
            self.assertIn("INCONCLUSIVE", self.command("prove", path, fn, code=3))
        self.assertIn("--witness expects", self.command("prove", path, "positive", "--witness", code=2))
        self.assertIn("expected a decimal", self.command("prove", path, "positive", "--witness", "256", code=2))

    def test_liquidity_rounding_and_narrowing(self):
        directory = ROOT / "examples/solana"
        proof = directory / "liquidity_proof.sated"
        words = directory / "words.sated"
        maximum = 2**64 - 1
        witness = json.dumps(dict(zip(("op", *"abcdefghi"), (5, 6, 5, 4, 3, 7, 10, 0, 0, 0))))
        self.assertIn("PROVED add_liquidity", self.command("prove", proof, "add_liquidity", "--timeout", 90,
                                                          "--witness", witness, timeout=105))
        actual = json.loads(self.command("run", directory / "finance.sated", "add_liquidity", witness))
        self.assertEqual(actual, dict(status=1, p=10, q=6, r=5, s=0, t=0))
        for fn in ("muldiv", "muldiv_up"):
            with self.subTest(fn=fn):
                self.assertIn("PROVED", self.command("prove", proof, fn, "--witness", maximum, maximum, maximum))
                self.assertIn("witness is excluded", self.command("prove", proof, fn, "--witness", 0, 1, 0, code=3))
                self.assertIn("u64 overflow", self.command("run", words, fn, 1 << 63, 2, 1, code=1))
        # (M-1)^2 = M*(M-2) + 1: floor fits exactly, rounding up overflows.
        boundary = (maximum - 1, maximum - 1, maximum - 2)
        self.assertEqual(self.command("run", words, "muldiv", *boundary).strip(), str(maximum))
        self.assertIn("u64 overflow", self.command("run", words, "muldiv_up", *boundary, code=1))
        self.assertIn("division by zero", self.command("run", words, "muldiv", 0, 1, 0, code=1))
        self.assertIn("precondition failed in ceil_ratio", self.command("run", words, "muldiv_up", 0, 1, 0, code=1))

    def test_checked_wide_arithmetic_negative_controls(self):
        path = self.example("""
fn product(a:u128,b:u128,d:u128)->u128 { a*b/d }
fn remainder(a:u128,d:u128)->u128 { a%d }
fn wrong_ceil(a:u64,b:u64,d:u64)->u128
    requires d > 0u64;
    ensures result == a.u128*b.u128/d.u128;
{ (a.u128*b.u128 + (d-1u64).u128)/d.u128 }
""")
        maximum = 2**128 - 1
        self.assertEqual(self.command("run", path, "product", maximum, 1, 1).strip(), str(maximum))
        # The final mathematical quotient fits, but the eager product overflows first.
        for fn, args, fault in (
            ("product", (1 << 127, 2, 2), "u128 overflow"),
            ("product", (0, 1, 0), "division by zero"),
            ("remainder", (maximum, 0), "remainder by zero"),
            ("wrong_ceil", (5, 7, 3), "postcondition failed"),
        ):
            with self.subTest(fn=fn, args=args):
                error = self.command("prove", path, fn, "--witness", *args, code=1)
                self.assertIn("COUNTEREXAMPLE", error)
                self.assertIn(fault, error)
        for fn, args in (("product", (maximum, 1, 1)), ("remainder", (0, 1)), ("wrong_ceil", (3, 7, 3))):
            with self.subTest(fn=fn):
                self.assertIn("INCONCLUSIVE", self.command("prove", path, fn, "--witness", *args, code=3))

    def test_prover_dependency_is_optional(self):
        env = {**os.environ, "PATH": ""}
        self.assertIn("needs Lean", self.command("prove", SHIPPING, "after_shipment", env=env, code=2))
        self.assertEqual(self.command("run", SHIPPING, "after_shipment", "9", "3", env=env), "6\n")

    def test_lean_obligations_agree_with_interpreter_at_boundaries(self):
        from sated.checker import load
        from sated.proof import lean_source
        from sated.runtime import Excluded, Fault, Machine, display

        functions = load("""
fn step(x:u8,y:u8,active:bool)->u8
    requires !active || y <= x;
    requires x < 255 || y + 1 > y;
    ensures result <= x;
{ if active { x - y } else { x + y } }
""")
        fn = functions["step"]
        definition = lean_source(functions, fn, (0, 0, False)).split("theorem admitted", 1)[0]
        declarations = [definition]
        outcomes = set()
        for x in (0, 1, 254, 255):
            for y in (0, 1, 254, 255):
                for active in (False, True):
                    args = (x, y, active)
                    try:
                        Machine(functions).invoke(fn, args, verify_entry=True)
                        outcome = "admitted"
                    except Excluded:
                        outcome = "excluded"
                    except Fault:
                        outcome = "fault"
                    outcomes.add(outcome)
                    for need in (False, True):
                        holds = outcome == "admitted" or (not need and outcome == "excluded")
                        prop = "contract " + " ".join(map(display, (need, *args)))
                        if not holds:
                            prop = "¬ (" + prop + ")"
                        declarations.append(f"example : {prop} := by simp [contract] <;> decide")
        self.assertEqual(outcomes, {"admitted", "excluded", "fault"})
        source = self.work / "Boundaries.lean"
        source.write_text("\n".join([*declarations, "end SatedProof"]), encoding="utf-8")
        result = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", str(source)],
                                cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_booking_call_and_independent_replay(self):
        path = ROOT / "examples/booking.sated"
        args = ("prove", path, "cancel", "--witness", "254", "true")
        self.assertIn("512 typed inputs", self.command(*args))
        self.assertIn("511 admitted, 1 excluded", self.command("verify", path, "cancel"))
        self.assertEqual(self.command("run", path, "cancel", "254", "true"), "255\n")
        self.assertEqual(self.command("run", path, "cancel", "255", "false"), "255\n")
        self.assertIn("witness is excluded", self.command("prove", path, "cancel", "--witness",
                                                          "255", "true", code=3))
        proof = self.command(*args, "--emit-lean")
        self.assertIn("-- Sated function return_seat", proof)
        file = self.work / "Booking.lean"
        file.write_text(proof, encoding="utf-8")
        replay = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", file.name],
                                cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(replay.returncode, 0, replay.stderr + replay.stdout)
        self.assertIn("'SatedProof.all_inputs'", replay.stdout)

    def test_caller_must_establish_callee_requires(self):
        path = ROOT / "examples/failures/unguarded_cancel.sated"
        self.assertIn("INCONCLUSIVE", self.command("prove", path, "cancel", code=3))
        msg = self.command("prove", path, "cancel", "--witness", "255", "true", code=1)
        self.assertIn("COUNTEREXAMPLE cancel(255, true)", msg)
        self.assertIn("precondition failed in return_seat", msg)
        self.assertIn("precondition failed in return_seat", self.command("verify", path, "cancel", code=1))
        self.assertIn("precondition failed in return_seat",
                      self.command("run", path, "cancel", "255", "true", code=1))
        binary = self.work / "cancel"
        self.command("build", path, "cancel", "-o", binary)
        bad = subprocess.run([binary, "255", "true"], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("precondition failed in return_seat", bad.stderr)

    def test_nested_imports_reuse_helpers_and_isolate_scopes(self):
        (self.work / "inner.sated").write_text("""
fn same(x:u8)->u8 requires x < 255; ensures result == x + 1; { x + 1 }
fn flag(x:u8)->bool {x < 255}
fn choose(b:bool,x:u8)->u8 requires !b || x < 255; { if b {same(x)} else {x} }
""")
        (self.work / "middle.sated").write_text("""
import "inner.sated" as inner;
fn same(x:u8)->u8 { inner.choose(inner.flag(x), x) }
""")
        path = self.example("""
import "middle.sated" as mid;
fn start(x:u8)->u8 ensures if x < 254 {result == x + 2} else {result == 255};
{ let a = mid.same(x); mid.same(a) }
""")
        proof = self.command("prove", path, "start", "--emit-lean")
        self.assertEqual(proof.count("-- Sated function same\n"), 2)
        self.assertEqual(proof.count("-- Sated function choose\n"), 1)
        self.assertEqual(self.command("run", path, "start", "254"), "255\n")

    def test_faults_in_arguments_callee_body_and_contracts(self):
        path = self.example("""
fn ignore(x:u8)->u8 {0}
fn true_if_room(x:u8)->bool requires x < 255; {true}
fn lie(x:u8)->u8 ensures result == x; {if x == 255 {0} else {x}}
fn unsafe_pre(x:u8)->u8 requires x + 1 > x; {x}
fn unsafe_body(x:u8)->u8 {let bad = x + 1; x}
fn eager(x:u8)->u8 {ignore(x + 1)}
fn trusting(x:u8)->u8 {let discarded = lie(x); x}
fn pre(x:u8)->u8 {unsafe_pre(x)}
fn body(x:u8)->u8 {unsafe_body(x)}
fn short_or(x:u8)->bool ensures result; { x == 255 || true_if_room(x) }
fn short_and(x:u8)->bool ensures result == (x < 255); {x < 255 && true_if_room(x)}
""")
        for fn in ("eager", "trusting", "pre", "body"):
            with self.subTest(fn=fn):
                self.assertIn("INCONCLUSIVE", self.command("prove", path, fn, code=3))
                self.assertIn("COUNTEREXAMPLE", self.command("prove", path, fn, "--witness", "255", code=1))
        for fn in ("short_or", "short_and"):
            self.assertIn("PROVED", self.command("prove", path, fn, "--witness", "255"))

    def test_transitive_call_budget_counts_only_executed_paths(self):
        # Fifteen calls at each place value make 16, 256 and 4096 entries including the root.
        source = "fn one()->u8 {0}\n"
        helpers = ["one"]
        for name in ("sixteen", "block", "exact"):
            calls = [f"{helper}()" for helper in helpers for _ in range(15)]
            locals_ = "".join(f"let n{i} = {call};" for i, call in enumerate(calls[:-1]))
            source += f"fn {name}()->u8 {{{locals_}{calls[-1]}}}\n"
            helpers.append(name)
        source += "fn too_many(take:bool)->u8 {if take {exact()} else {0}}\n"
        source += "fn guarded(take:bool)->u8 requires !take; {if take {exact()} else {0}}"
        path = self.example(source)
        self.assertIn("PROVED exact", self.command("prove", path, "exact"))
        self.assertIn("PROVED guarded", self.command("prove", path, "guarded"))
        self.assertIn("INCONCLUSIVE", self.command("prove", path, "too_many", code=3))
        self.assertIn("budget exhausted", self.command("run", path, "too_many", "true", code=3))

    def test_reservation_contract_and_caller_replay(self):
        stock = ROOT / "examples/industry/stock.sated"
        for entry in ("reserve", "backorder"):
            self.assertIn("4,294,967,296 typed inputs",
                          self.command("prove", stock, entry, "--witness", "4", "6"))
            proof = self.command("prove", stock, entry, "--witness", "4", "4", "--emit-lean")
            file = self.work / "Stock.lean"
            file.write_text(proof, encoding="utf-8")
            replay = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", file.name],
                                    cwd=self.work, capture_output=True, text=True, timeout=30)
            self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)
            self.assertIn("'SatedProof.all_inputs'", replay.stdout)
        for entry, expected in (("reserve", ['{"ok":0}', '{"err":2}', '{"ok":65535}', '{"err":65535}']),
                                ("backorder", ["0", "2", "0", "65535"])):
            binary = self.work / entry
            self.command("build", stock, entry, "-o", binary)
            for args, answer in zip([("4", "4"), ("4", "6"), ("65535", "0"), ("0", "65535")], expected):
                self.assertEqual(self.command("run", stock, entry, *args).strip(), answer)
                self.assertEqual(subprocess.check_output([binary, *args], text=True).strip(), answer)

    def test_reservation_negative_controls(self):
        for name, entry, good, bad, fault, detail in (
                ("reservation_boundary", "reserve", ("5", "4"), ("4", "4"),
                 "postcondition failed in reserve", 'result={"err":0}'),
                ("inactive_reservation", "remaining", ("4", "4"), ("4", "6"),
                 "inactive variant alternative ok", "inactive variant alternative ok")):
            with self.subTest(example=name):
                path = ROOT / f"examples/failures/{name}.sated"
                self.assertIn("INCONCLUSIVE", self.command("prove", path, entry, "--witness", *good, code=3))
                err = self.command("prove", path, entry, "--witness", *bad, code=1)
                self.assertIn(f"COUNTEREXAMPLE {entry}({', '.join(bad)})", err)
                self.assertIn(detail, err)
                self.assertIn(fault, self.command("run", path, entry, *bad, code=1))
                binary = self.work / name
                self.command("build", path, entry, "-o", binary)
                native = subprocess.run([binary, *bad], capture_output=True, text=True)
                self.assertEqual(native.returncode, 1)
                self.assertIn(fault, native.stderr)

    def test_mixed_payloads_distinct_tags_and_helper_parameters(self):
        path = self.example("""
variant Answer(flag: bool, count: u8, total: u16)
fn flag(x:bool)->Answer {Answer.flag(x)}
fn select(b:bool,x:u8)->Answer {if b {Answer.count(x)} else {Answer.total(x.u16)}}
fn read(a:Answer)->u16 requires a.is_count || a.is_total;
{if a.is_total {a.total} else {a.count.u16}}
fn caller(b:bool,x:u8)->u16 ensures result == x.u16; {read(select(b,x))}
fn flags(b:bool)->bool ensures result == b; {flag(b).flag}
fn same(x:u8)->bool ensures !result; {Answer.count(x) == Answer.total(x.u16)}
fn equal(b:bool)->bool ensures result; {flag(b) == Answer.flag(b)}
fn safe(b:bool)->bool ensures result; {let a=flag(b); !a.is_count || a.count == 3}
fn constructed(x:u8)->Answer {Answer.count(x + 1)}
fn miscount(x:u8)->Answer ensures result == Answer.count(x);
{Answer.count(if x == 3 {0} else {x})}
fn inactive(b:bool)->bool {let a=select(b,0); a.flag}
""")
        for entry in ("caller", "flags", "same", "equal", "safe"):
            self.assertIn("PROVED", self.command("prove", path, entry))
        self.assertIn("INCONCLUSIVE", self.command("prove", path, "constructed", code=3))
        self.assertIn("u8 overflow", self.command("prove", path, "constructed", "--witness", "255", code=1))
        self.assertIn("inactive variant alternative flag", self.command("prove", path, "inactive", code=1))
        self.assertIn("INCONCLUSIVE", self.command("prove", path, "miscount", code=3))
        self.assertIn('result={"count":0}', self.command("prove", path, "miscount", "--witness", "3", code=1))
        self.assertIn("entry parameters", self.command("prove", path, "read", code=3))

    def test_variants_with_text_and_record_payloads(self):
        path = self.example("""
record Row(n:u8)
variant Mixed(ok:u8, err:text)
variant Tagged(row:Row, other:u8)
fn text_case()->Mixed {Mixed.ok(0)}
fn row_case()->Tagged {Tagged.other(0)}
fn local()->bool {let m=Mixed.ok(0); m.is_ok}
""")
        for entry in ("text_case", "row_case", "local"):
            self.assertIn("PROVED", self.command("prove", path, entry))

    def test_label_lengths_and_kernel_replay(self):
        path = ROOT / "examples/industry/label.sated"
        value = "Paket 📦"
        source = self.command("prove", path, "check_label", "--witness", value, "--emit-lean")
        self.assertIn("x0.utf8ByteSize ≤ 65535", source)
        file = self.work / "Label.lean"
        file.write_text(source, encoding="utf-8")
        replay = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", file.name],
                                cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)
        self.assertIn("'SatedProof.all_inputs'", replay.stdout)
        self.assertIn("65,535 UTF-8 bytes", self.command("prove", path, "check_label",
                                                         "--witness", "a" * 65535))
        self.assertIn("exceeds 65535 UTF-8 bytes", self.command("prove", path, "check_label",
                                                                "--witness", "📦" * 16384, code=2))
        wrong = ROOT / "examples/failures/label_width.sated"
        self.assertIn("INCONCLUSIVE", self.command("prove", wrong, "fits", "--witness", "A", code=3))
        self.assertIn('COUNTEREXAMPLE fits("ééé")', self.command("prove", wrong, "fits",
                                                                "--witness", "ééé", code=1))

    def test_inspection_proves_both_tags_and_exact_error(self):
        path = ROOT / "examples/industry/inspection.sated"
        self.assertIn("281,474,976,710,656", self.command("prove", path, "inspect"))
        wrong = self.example(path.read_text().replace('Inspection.err("reversed_bounds")',
                                                     'Inspection.err("out_of_range")'))
        self.assertIn("INCONCLUSIVE", self.command("prove", wrong, "inspect", code=3))
        self.assertIn('result={"err":"out_of_range"}', self.command("prove", wrong, "inspect",
                                                                    "--witness", "100", "110", "90", code=1))

    def test_text_calls_equality_and_guards(self):
        path = self.example("""
variant Reply(ok:text, err:text, count:u16)
fn keep(x:text)->text ensures result == x; {x}
fn get(r:Reply)->text requires r.is_ok; {r.ok}
fn roundtrip(x:text)->text ensures result == x; {get(Reply.ok(keep(x)))}
fn same(x:text,y:text)->bool ensures result == (x == y); {Reply.ok(x) == Reply.ok(y)}
fn tags(x:text)->bool ensures result; {Reply.ok(x) != Reply.err(x) && Reply.ok(x) != Reply.count(0u16)}
fn mixed(n:u16)->u16 ensures result == n; {Reply.count(n).count}
fn inactive(x:text)->text {Reply.ok(x).err}
fn size(x:text)->bool ensures result; {x.length <= x.byte_length && x.byte_length <= 65535u16}
fn only(x:text)->text requires x == "yes"; {x}
fn wrong(x:text)->text {get(Reply.err(x))}
fn parse(x:text)->u16 {x.to_u16}
""")
        for entry in ("roundtrip", "same", "tags", "mixed", "size"):
            self.assertIn("PROVED", self.command("prove", path, entry))
        self.assertIn("witness is excluded", self.command("prove", path, "only", code=3))
        self.assertIn("PROVED only", self.command("prove", path, "only", "--witness", "yes"))
        self.assertIn("precondition failed in get", self.command("prove", path, "wrong", code=1))
        self.assertIn("inactive variant alternative err", self.command("prove", path, "inactive", code=1))
        self.assertIn("text is not a canonical u16", self.command("prove", path, "parse", code=1))
        self.assertIn("INCONCLUSIVE", self.command("prove", path, "parse", "--witness", "5", code=3))
        self.assertEqual(self.command("run", path, "same", "é", "e\u0301").strip(), "false")

    def test_text_literals_roundtrip_through_lean(self):
        from sated.proof import lean_literal
        value = '\0\b\f\r\n\t"\\é\u2028📦'
        literal = json.dumps(value, ensure_ascii=True)
        path = self.example(f"fn sample()->text ensures result == {literal}; {{ {literal} }}")
        self.assertIn("PROVED sample", self.command("prove", path, "sample"))
        file = self.work / "Literal.lean"
        file.write_text(f"example : ({lean_literal(value)} : String).toList.map Char.toNat = "
                        f"{list(map(ord, value))} := by decide\n", encoding="utf-8")
        replay = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", file.name],
                                cwd=self.work, capture_output=True, text=True, timeout=30)
        self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)

    def test_modular_row_contract_and_native_replay(self):
        path = ROOT / "examples/report.sated"
        proof = self.command("prove", path, "read_row", "--witness", "José,260", "7", "--emit-lean")
        binary = self.work / "read_row"
        self.command("build", path, "read_row", "-o", binary)
        cases = [
            ("José,260", 7, {"ok": {"name": "José", "count": 260}}),
            ("📦,0", 1, {"ok": {"name": "📦", "count": 0}}),
            ("X,65535", 65535, {"ok": {"name": "X", "count": 65535}}),
            ("missing", 0, {"err": {"row": 0, "field": "row", "code": "missing_comma"}}),
            (",01", 9, {"err": {"row": 9, "field": "name", "code": "empty_name"}}),
        ]
        for line in ("X,65536", "X,01", "X,١", "X,1,2", "X,"):
            cases.append((line, 42, {"err": {"row": 42, "field": "count", "code": "invalid_u16"}}))
        for line, row, answer in cases:
            with self.subTest(line=line):
                self.assertEqual(json.loads(self.command("run", path, "read_row", line, str(row))), answer)
                self.assertEqual(json.loads(subprocess.check_output([binary, line, str(row)])), answer)
        # Check the emitted parser definitions independently against fixed, concrete results.
        from sated.proof import lean_literal
        checks = []
        for s, sep, present, left, right in [
                ("a📦b📦c", "📦", True, "a", "b📦c"), ("", ",", False, "", ""),
                ("plain", ",", False, "plain", ""), (",", ",", True, "", "")]:
            args = " ".join(map(lean_literal, (s, sep)))
            rhs = ", ".join(map(lean_literal, (present, left, right)))
            checks.append(f"example : SatedProof.splitText {args} = ({rhs}) := by decide")
        for value, expected in [("0", 0), ("8", 8), ("65535", 65535), ("65536", None),
                                ("00000", None), ("1,2", None), ("١", None), ("+4", None), ("", None)]:
            rhs = "none" if expected is None else f"some {expected}"
            checks.append(f"example : (SatedProof.decimalWord {lean_literal(value)}).map Fin.val = {rhs} := by decide")
        file = self.work / "Row.lean"
        file.write_text(proof + "\n".join(checks) + "\n", encoding="utf-8")
        result = subprocess.run(["lean", "-t", "0", "-DwarningAsError=true", file.name], cwd=self.work,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("SatedProof.all_inputs", result.stdout)

    def test_record_witness_and_field_bounds(self):
        path = self.example("""
record Sample(code:u8, limit:u16, ready:bool, note:text)
fn keep(s:Sample)->Sample ensures result == s; {Sample(s.code,s.limit,s.ready,s.note)}
fn roundtrip(s:Sample)->bool ensures result; {
    let r=keep(s);
    r.code.u16 <= 255u16 && r.limit <= 65535u16 && r.ready == s.ready
    && r.note.length <= r.note.byte_length && r.note.byte_length <= 65535u16
}
record Pair(a:u8,b:bool)
fn pair(p:Pair)->Pair {p}
""")
        witness = '{"note":"é","ready":true,"limit":65535,"code":255}'
        self.assertIn("PROVED roundtrip", self.command("prove", path, "roundtrip", "--witness", witness))
        self.assertIn("checked record result", self.command("prove", path, "keep"))
        self.assertEqual(json.loads(self.command("run", path, "keep", witness)), json.loads(witness))
        self.assertIn("512 typed inputs", self.command("prove", path, "pair"))
        for bad in ["null", "{}", '{"a":true,"b":false}', '{"a":256,"b":true}',
                    '{"a":1,"b":true,"extra":0}', '{"a":1,"a":2,"b":false}', '{"a":0,"b":1}']:
            with self.subTest(value=bad):
                self.command("prove", path, "pair", "--witness", bad, code=2)

    def test_record_faults_and_counterexamples(self):
        path = ROOT / "examples/failures/wrong_error_row.sated"
        self.assertIn("INCONCLUSIVE", self.command("prove", path, "check_count", "--witness", "5", "7", code=3))
        detail = 'result={"err":{"row":1,"field":"count","code":"invalid_u16"}}'
        self.assertIn(detail, self.command("prove", path, "check_count", "--witness", "65536", "42", code=1))
        path = self.example("""
record Pair(a:u8,b:u8)
variant Either(left:Pair,right:Pair)
fn bad(x:u8)->u8 { let p=Pair(0,x+1); p.a }
fn unsafe(x:u8)->u8 { Either.right(Pair(x,0)).left.a }
fn guarded(x:u8)->u8 { let p=Either.right(Pair(x,0)); if p.is_left {p.left.b} else {p.right.a} }
fn same(x:u8)->bool ensures !result; {Either.left(Pair(0,x)) == Either.right(Pair(0,x))}
fn swapped(x:u8,y:u8)->Pair ensures result == Pair(x,y); {Pair(y,x)}
fn delim(x:text,d:text)->text requires d.length == 1u16; {x.before(d)}
fn unguarded(x:text,d:text)->text {x.after(d)}
""")
        self.assertIn("PROVED", self.command("prove", path, "same"))
        self.assertIn("PROVED", self.command("prove", path, "guarded"))
        self.assertIn("u8 overflow", self.command("prove", path, "bad", "--witness", "255", code=1))
        self.assertIn("inactive variant alternative left", self.command("prove", path, "unsafe", code=1))
        self.assertIn('result={"a":2,"b":1}', self.command("prove", path, "swapped", "--witness", "1", "2", code=1))
        self.assertIn("PROVED", self.command("prove", path, "delim", "--witness", "a📦b", "📦"))
        self.assertIn("delimiter must be one Unicode scalar",
                      self.command("prove", path, "unguarded", "--witness", "a", "xy", code=1))
