import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class EditorDiagnosticsTests(unittest.TestCase):
    def diagnostics(self, path, expected_status):
        run = subprocess.run([sys.executable, "-m", "sated", "check", str(path), "--json"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, expected_status, run.stderr)
        return json.loads(run.stdout)

    def test_imported_error_and_fix(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "main.sated"
            module = entry.with_name("labels.sated")
            entry.write_text('import "labels.sated" as labels;\nfn main() -> text { labels.name() }')
            line = 'fn name() -> text { "😀" wrong }'
            module.write_bytes(("// header\r\n" + line).encode())
            diagnostics = self.diagnostics(entry, 2)
            self.assertEqual(len(diagnostics), 1)
            error = diagnostics[0]
            self.assertEqual(error["uri"], module.as_uri())
            self.assertEqual(error["message"], "expected '}', found 'wrong'")
            self.assertEqual(error["range"], {"start": {"line": 1, "character": 25},
                                              "end": {"line": 1, "character": 30}})
            module.write_text(line.replace(" wrong", ""))
            self.assertEqual(self.diagnostics(entry, 0), [])

    def test_missing_closing_brace_at_eof(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "main.sated"
            entry.write_text("fn main() -> u8 { 1\n")
            point = {"line": 1, "character": 0}
            self.assertEqual(self.diagnostics(entry, 2)[0]["range"], {"start": point, "end": point})
