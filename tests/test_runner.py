import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sated.test_runner import Case, Suite, expected_output, run_case

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/attendance.satedtest"
SOURCE = ROOT / "examples/attendance_file.sated"


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.suite = self.work / "my tests.satedtest"

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, "-m", "sated", "test", *args], cwd=ROOT,
                              env=env, capture_output=True, text=True, check=False)

    def attendance(self, total):
        text = FIXTURE.read_text(encoding="utf-8").replace("../examples/attendance_file.sated",
                                                          str(SOURCE)).replace('"total":640', f'"total":{total}')
        self.suite.write_text(text, encoding="utf-8")

    def test_wrong_expectation_reports_both_then_restored_passes(self):
        self.attendance(641)
        bad = self.cli(self.work)
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("3 passed, 1 failed, 4 cases run", bad.stdout)
        self.assertIn(f"{self.suite}:3: three attendance rows", bad.stderr)
        for backend in ("interpreter", "native"):
            self.assertIn(backend + ': expected stdout {"rows":3,"total":641}', bad.stderr)
        self.assertEqual(bad.stderr.count('actual stdout   {"rows":3,"total":640}'), 2)
        self.attendance(640)
        good = self.cli(self.suite)
        self.assertEqual((good.returncode, good.stderr), (0, ""))
        self.assertIn("4 passed, 0 failed, 4 cases run", good.stdout)

    def test_no_cases_and_malformed_cases_are_errors(self):
        result = self.cli(self.work)
        self.assertEqual(result.returncode, 2)
        self.assertIn("0 cases run", result.stderr)
        header = b'{"source":"app.sated","function":"f"}\n'
        for raw, expected in [(b"", "0 cases run"), (header, "0 cases run"),
                              (b'\n\xff\n', ":2:"), (header + b'\n{', ":3:"),
                              (header + b'{"name":"n","args":[],"expect":0,"expect":1}', "duplicate JSON key"),
                              (header + b'{"name":"n","args":[],"expect":NaN}', "invalid JSON constant"),
                              (header + b'{"name":"n","args":[],"expect":true,"typo":1}', "expected name"),
                              (header + b'{"name":"n","args":[1],"expect":0}', "array of CLI strings"),
                              (header + b'{"name":"n","args":[],"error":0}', "expected name")]:
            with self.subTest(raw=raw):
                self.suite.write_bytes(raw)
                result = self.cli(self.suite)
                self.assertEqual(result.returncode, 2)
                self.assertIn(expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_suite_discovery_ignores_unrelated_files(self):
        (self.work / "lib.sated").write_text("fn value()->u8{42}")
        (self.work / "app.sated").write_text(
            'import "lib.sated" as lib; fn answer()->u8{lib.value()}')
        self.suite.write_text('{"source":"app.sated","function":"answer"}\n'
                              '{"name":"imported answer","args":[],"expect":42}\n')
        (self.work / "notes.json").write_text("unrelated data")
        for path in (self.suite, self.work):
            result = self.cli(path)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertIn("1 passed, 0 failed", result.stdout)

    def test_nested_discovery_function_arguments_and_shared_source(self):
        nested = self.work / "sub dir"
        nested.mkdir()
        (self.work / "functions.sated").write_text('fn same(t:text)->text{t} fn yes()->bool{true}')
        rows = [{"source":"../functions.sated", "function":"same"},
                {"name":"leading option", "args":["--help"], "expect":"--help"},
                {"name":"unicode", "args":["José"], "expect":"José"}]
        (nested / "a.satedtest").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        self.suite.write_text('{"source":"functions.sated","function":"yes"}\n'
                              '{"name":"boolean","args":[],"expect":true}\n')
        result = self.cli(self.work)
        self.assertEqual((result.returncode,result.stderr),(0,""))
        self.assertIn("3 passed, 0 failed, 3 cases run", result.stdout)
        self.assertLess(result.stdout.index("boolean"), result.stdout.index("leading option"))

    def test_validation_prevents_partial_success_and_missing_compiler_is_error(self):
        self.attendance(640)
        invalid = self.work / "z.satedtest"
        invalid.write_text(json.dumps({"source": str(SOURCE), "function": "attendance"}) + "\n"
                           + '{"name":"wrong entry kind","args":[],"expect":0}')
        result = self.cli(self.work)
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{invalid}:1: unknown function", result.stderr)
        self.assertEqual(result.stdout, "")
        invalid.unlink()
        result = self.cli(self.work, env={**os.environ,"PATH":""})
        self.assertEqual(result.returncode, 2)
        self.assertIn("compiler named cc", result.stderr)

    def test_expected_json_types_and_output_channels(self):
        case = Case("sample:2","boolean", b"", (), 0, True)
        for code, out, err in [(0,b"1\n",b""),(1,b"true\n",b""),(0,b"true\n",b"unexpected"),
                               (0,b"",b"true\n"),(0,b'{"a":0,"a":1}',b"")]:
            proc = subprocess.CompletedProcess([], code, out, err)
            self.assertIsNotNone(expected_output(proc, case))
        self.assertIsNone(expected_output(subprocess.CompletedProcess([],0,b"true\n",b""),case))

    def test_backend_disagreement_and_changed_prior_report_are_visible(self):
        from unittest.mock import patch
        suite = Suite("suite:1", SOURCE, "stream", "attendance", ())
        case = Case("suite:2", "example", b"", (), 1, {"err": "bad"})
        def observe(cmd, cwd, data):
            if "--output" in cmd and cmd[0] == "native":
                (self.work / "report.json").write_bytes(b"replaced")
            err = b'{"err":"bad"}\n' if cmd[0] != "native" else b'{"err": "bad"}\n'
            return subprocess.CompletedProcess(cmd, 1, b"", err)
        with patch("sated.test_runner.invoke", side_effect=observe):
            errors = run_case(suite, case, ["interpreter"], ROOT, "native", self.work)
        self.assertTrue(any("backend mismatch" in e for e in errors))
        self.assertTrue(any("native --output" in e and "replaced" in e for e in errors))
