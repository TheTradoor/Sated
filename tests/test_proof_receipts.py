import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProofReceipts(unittest.TestCase):
    def test_proved_excluded_and_counterexample(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.sated"
            path.write_text("fn f(x:u8)->u8 authorizes x>0; ensures result==x; {x}")
            def run(value, *options):
                proc = subprocess.run([sys.executable, "-m", "sated", "prove", path, "f", "--json",
                                       *options, "--witness", value], cwd=ROOT, capture_output=True, text=True)
                return proc.returncode, json.loads(proc.stdout)
            invalid = subprocess.run([sys.executable, "-m", "sated", "prove", path, "f", "--timeout", "0"],
                                     cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(invalid.returncode, 2)
            self.assertIn("--timeout", invalid.stderr)
            code, proof = run("1", "--timeout", "60")
            self.assertEqual(proof["timeout_seconds"], 60)
            self.assertEqual((code, proof["status"], proof["authorization_clauses"]), (0, "proved", 1))
            self.assertEqual(set(proof["theorem_axioms"]), {"SatedProof.admitted", "SatedProof.all_inputs"})
            code, skip = run("0")
            self.assertEqual(skip["timeout_seconds"], 30)
            self.assertEqual((code, skip["status"]), (3, "inconclusive"))
            path.write_text("fn f(x:u8)->u8 ensures result!=x; {x}")
            code, bad = run("1")
            self.assertEqual((code, bad["status"]), (1, "counterexample"))
            self.assertNotEqual(bad["normalized_sources_sha256"], proof["normalized_sources_sha256"])
