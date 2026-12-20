from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from sated.project_init import init_project


ROOT = Path(__file__).resolve().parents[1]


class ProjectInitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / "my first project"

    def init(self):
        return subprocess.run([sys.executable, "-m", "sated", "init", self.target],
                              cwd=ROOT, capture_output=True, text=True)

    def test_existing_empty_directory_keeps_its_identity_and_permissions(self):
        self.target.mkdir(mode=0o750)
        before = self.target.stat()
        result = self.init()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        after = self.target.stat()
        self.assertEqual((before.st_ino, before.st_mode), (after.st_ino, after.st_mode))
        paths = {p.relative_to(self.target).as_posix() for p in self.target.rglob("*") if p.is_file()}
        self.assertEqual(paths, {"README.md", "src/main.sated", "tests/main.satedtest"})

    def test_populated_directory_and_file_are_preserved(self):
        self.target.write_bytes(b"personal notes")
        self.assertEqual(self.init().returncode, 2)
        self.assertEqual(self.target.read_bytes(), b"personal notes")
        self.target.unlink()
        self.target.mkdir()
        hidden = self.target / ".notes"
        hidden.write_bytes(b"personal notes")
        self.assertEqual(self.init().returncode, 2)
        self.assertEqual(list(self.target.iterdir()), [hidden])
        self.assertEqual(hidden.read_bytes(), b"personal notes")

    def test_destination_symlinks_are_preserved(self):
        for name, present in [("real", True), ("absent", False)]:
            with self.subTest(name=name):
                dest = self.root / name
                if present:
                    dest.mkdir()
                self.target.symlink_to(dest, target_is_directory=True)
                self.assertEqual(self.init().returncode, 2)
                self.assertTrue(self.target.is_symlink())
                if present:
                    self.assertEqual(list(dest.iterdir()), [])
                else:
                    self.assertFalse(dest.exists())
                self.target.unlink()

    def test_two_inits_have_one_winner(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(self.init) for _ in range(2)]
        results = [attempt.result() for attempt in attempts]
        self.assertEqual(sorted(result.returncode for result in results), [0, 2])
        for name in ["README.md", "src/main.sated", "tests/main.satedtest"]:
            self.assertEqual((self.target / name).read_bytes(),
                             (ROOT / "sated/starter" / Path(name).name).read_bytes())

    def test_write_failure_rolls_back_only_our_files(self):
        original_open = Path.open

        def fail_on_last(path, mode="r", *args, **kwargs):
            if mode == "xb" and path == self.target / "tests/main.satedtest":
                (self.target / "personal.txt").write_bytes(b"keep")
                raise OSError("simulated write failure")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail_on_last), self.assertRaisesRegex(OSError, "write failure"):
            init_project(self.target)
        self.assertEqual([p.name for p in self.target.iterdir()], ["personal.txt"])
        self.assertEqual((self.target / "personal.txt").read_bytes(), b"keep")

    def test_late_collision_preserves_existing_file(self):
        original_open = Path.open
        last = self.target / "tests/main.satedtest"

        def create_before_open(path, mode="r", *args, **kwargs):
            if path == last and mode == "xb":
                with original_open(path, "wb") as file:
                    file.write(b"keep this test")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", create_before_open), self.assertRaises(FileExistsError):
            init_project(self.target)
        self.assertEqual(last.read_bytes(), b"keep this test")
        self.assertFalse((self.target / "README.md").exists())
        self.assertFalse((self.target / "src").exists())
