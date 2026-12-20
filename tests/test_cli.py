import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_language import CALL_STRESS

ROOT = Path(__file__).resolve().parents[1]
BASE = [sys.executable, "-m", "sated"]


class Commands(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.temp = Path(self.workspace.name)
        self.src = self.temp / "trial.sated"

    def call(self, args, code, expected, env=None):
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        stream = proc.stderr if code else proc.stdout
        self.assertIn(expected, stream)
        self.assertNotIn("Traceback", stream)
        return proc

    def test_public_commands(self):
        file = "examples/vault.sated"
        self.call(BASE + ["check", file], 0, "1 function(s)")
        self.call(BASE + ["--version"], 0, "Sated 0.1.0-alpha.18")
        self.call(BASE + ["run", file, "withdraw", "100", "40"], 0, "60\n")
        self.call(BASE + ["run", file, "withdraw", "10", "11"], 1, "precondition failed")
        self.call(BASE + ["verify", file], 0, "32640 admitted, 32896 excluded, 65536 total")
        self.call(BASE + ["verify", "examples/booking.sated"], 0, "PASS cancel")
        self.call(BASE + ["verify", file, "withdraw", "--max-cases", "12"], 3, "INCONCLUSIVE")
        self.call(BASE + ["verify", file, "--max-cases", "0"], 2, "must be positive")
        self.call(BASE + ["run", file, "nope"], 2, "unknown entry")
        self.call(BASE + ["run", file, "withdraw"], 2, "expects 2")
        self.call(BASE + ["emit-c", file, "withdraw"], 0, "int sated_fn_withdraw(")

    def test_ethereum_abi_and_target_errors(self):
        import json

        inventory = "examples/portable/inventory.sated"
        abi = json.loads(self.call(BASE + ["emit-abi", inventory, "reserve"], 0, "uint64").stdout)
        self.assertEqual([p["type"] for p in abi[0]["inputs"]], ["uint64", "uint64"])
        self.assertEqual([entry["type"] for entry in abi], ["function", "error"])
        ts = self.call(BASE + ["emit-abi", inventory, "reserve", "--typescript"], 0, "export const abi").stdout
        self.assertEqual(json.loads(ts.removeprefix("export const abi = ").removesuffix(" as const;\n")), abi)
        self.src.write_text("fn scalar(x:u64)->u64 {x}")
        original = self.src.read_bytes()
        self.call(BASE + ["build", self.src, "scalar", "--target", "evm", "-o", self.src], 2, "different")
        self.assertEqual(self.src.read_bytes(), original)
        self.src.write_text("fn unsupported(x:text)->u16 {x.length}")
        output = self.temp / "existing.json"
        output.write_text("keep")
        self.call(BASE + ["build", self.src, "unsupported", "--target", "evm", "-o", output],
                  2, "portable IR does not support type text")
        self.assertEqual(output.read_text(), "keep")

    def test_expected_failures_and_replay(self):
        file = "examples/failures/off_by_one.sated"
        message = "postcondition failed in withdraw (result=1)"
        self.call(BASE + ["verify", file], 1, "COUNTEREXAMPLE withdraw(balance=1, amount=1): " + message)
        self.call(BASE + ["run", file, "withdraw", "1", "1"], 1, message)
        self.call(BASE + ["verify", "examples/failures/empty_domain.sated"], 1, "VACUOUS")

    def test_file_diagnostics(self):
        self.call(BASE + ["check", self.src], 2, self.src.name)
        self.src.write_bytes(b"\xff")
        self.call(BASE + ["check", self.src], 2, "UTF-8")
        self.src.write_bytes(b" " * 131073)
        self.call(BASE + ["check", self.src], 2, "source exceeds")
        self.src.write_bytes(b"// ok\r\nfn f()->u8 {\r@}")
        self.call(BASE + ["check", self.src], 2, ":3:1:")

    def test_cli_literals(self):
        for arg in ("+2", "-1", " 1", "0xff", "01", "999", "١"):
            self.call(BASE + ["run", "examples/sensor.sated", "bucket", arg], 2, "decimal u8")
        self.call(BASE + ["run", "examples/booking.sated", "cancel", "1", "True"], 2, "true or false")
        self.call(BASE + ["run", "examples/booking.sated", "cancel", "1", "false"], 0, "1\n")

    @unittest.skipUnless(shutil.which("cc"), "requires cc")
    def test_native_executable_and_build_integrity(self):
        self.src.write_text(CALL_STRESS)
        binary = self.temp / "app"
        self.call(BASE + ["build", self.src, "f", "-o", binary], 0, "Built")
        self.call([binary], 3, "function-call budget exhausted")
        self.call(BASE + ["run", self.src, "f"], 3, "function-call budget exhausted")
        self.call(BASE + ["build", "examples/booking.sated", "cancel", "-o", binary], 0, "Built")
        self.call([binary, "255", "false"], 0, "255")
        self.call([binary, "255", "true"], 1, "precondition failed in cancel")
        self.call([binary, "254", "true"], 0, "255")
        for args in (["01", "true"], ["1", "False"], ["1"], ["+1", "true"], ["2", ""]):
            self.call([binary, *args], 2, "expected")
        original = binary.read_bytes()
        self.src.write_text("fn")
        self.call(BASE + ["build", self.src, "f", "-o", binary], 2, "expected a name")
        self.assertEqual(binary.read_bytes(), original)

    def test_build_error_paths(self):
        self.src.write_text("fn f()->u8{0}")
        self.call(BASE + ["build", self.src, "f", "-o", self.src], 2, "different")
        self.assertEqual(self.src.read_text(), "fn f()->u8{0}")
        self.call(BASE + ["build", self.src, "f", "-o", self.temp / "app"], 2, "compiler named cc",
                  env={**os.environ, "PATH": ""})
