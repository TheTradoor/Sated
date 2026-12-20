"""Exercise the public proof command, its replay artifact and negative controls."""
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

    def command(self, *arguments, code=0, env=None):
        result = subprocess.run([sys.executable, "-m", "sated", *arguments], cwd=ROOT,
                                env=env, capture_output=True, text=True, timeout=45)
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
        for fn in ("impossible", "square", "length", "call"):
            self.assertIn("INCONCLUSIVE", self.command("prove", path, fn, code=3))
        self.assertIn("--witness expects", self.command("prove", path, "positive", "--witness", code=2))
        self.assertIn("expected a decimal", self.command("prove", path, "positive", "--witness", "256", code=2))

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
        definition = lean_source(fn, (0, 0, False)).split("theorem admitted", 1)[0]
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
