import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class EditorDiagnosticsTests(unittest.TestCase):
    def diagnostics(self, path, expected_status, buffer=None, contents=None):
        command = [sys.executable, "-m", "sated", "check", str(path), "--json"]
        if buffer is not None:
            command.extend(["--buffer", str(buffer)])
        run = subprocess.run(command, input=contents, capture_output=True, text=True)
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

    def test_unsaved_import_error_then_fix(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "main.sated"
            entry.write_text('import "labels.sated" as labels; fn main() -> text { labels.name() }')
            module = entry.with_name("labels.sated")
            saved = 'fn name() -> text { "saved" }'
            module.write_text(saved)
            buffer = '// edit\r\nfn name() -> text { "😀" wrong }'
            error, = self.diagnostics(entry, 2, module, buffer)
            self.assertEqual(error["uri"], module.as_uri())
            self.assertEqual(error["range"], {"start": {"line": 1, "character": 25},
                                              "end": {"line": 1, "character": 30}})
            self.assertEqual(self.diagnostics(entry, 0, module, buffer.replace(" wrong", "")), [])
            self.assertEqual(module.read_text(), saved)

    def test_new_entry_buffer(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "new.sated"
            self.assertEqual(self.diagnostics(entry, 0, entry, "fn main() -> u8 { 7 }"), [])
            error, = self.diagnostics(entry, 2, entry, "")
            self.assertEqual(error["uri"], entry.as_uri())
            self.assertIn("expected at least one function", error["message"])
            self.assertFalse(entry.exists())

    def test_batch_errors_are_json_and_do_not_check_stale_disk_text(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "main.sated"
            entry.write_text("fn main() -> u8 { 1 }")
            for data in ("[1]", '{"a":1}', '{"a":"x","./a":"y"}', "{"):
                with self.subTest(data=data):
                    run = subprocess.run([sys.executable, "-m", "sated", "check", str(entry),
                                          "--json", "--buffers"], input=data, text=True,
                                         capture_output=True)
                    self.assertEqual(run.returncode, 2)
                    error, = json.loads(run.stdout)
                    self.assertEqual(error["uri"], entry.as_uri())
                    self.assertTrue(error["message"])
