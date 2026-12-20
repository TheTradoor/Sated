"""Filesystem, name resolution, diagnostics and end-to-end module regressions."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sated.modules import load_project
from sated.runtime import Machine
from sated.syntax import SatedError

ROOT = Path(__file__).resolve().parents[1]


class LocalModules(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.project = self.work / "app"
        self.project.mkdir()

    def file(self, name, source):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def cli(self, args, status=0):
        proc = subprocess.run([sys.executable, "-m", "sated", *args], cwd=self.work,
                              env={**os.environ, "PYTHONPATH": str(ROOT)},
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc.stderr if status else proc.stdout

    def test_all_commands_and_imported_entry_from_outside_project(self):
        root = ROOT / "examples/report.sated"
        self.assertIn("OK", self.cli(["check", root]))
        self.assertEqual(self.cli(["run", root, "read_row", "José,260", "7"]),
                         '{"ok":{"name":"José","count":260}}\n')
        self.assertIn('"has_comma":true', self.cli(["run", root, "parser.split_row", "A,1"]))
        self.assertIn("PASS sample_count", self.cli(["verify", root, "sample_count"]))
        self.assertIn("MATCH", self.cli(["compare", root, "expected_count", "sample_count"]))
        c = self.file("generated.c", self.cli(["emit-c", root, "read_row"]))
        app = self.work / "report"
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-pedantic", c, "-o", app],check=True)
        expected = '{"err":{"row":7,"field":"count","code":"invalid_u16"}}\n'
        for backend in ("emit-c", "build"):
            if backend == "build":
                self.cli(["build", root, "read_row", "-o", app])
            self.assertEqual(subprocess.check_output([app, "José,65536", "7"], text=True), expected)

    def test_diamond_and_nominal_types(self):
        self.file("common/types.sated", "record Item(x:u8)")
        self.file("lib/a.sated", 'import "../common/types.sated" as t;\nfn same()->t.Item{t.Item(3)}')
        self.file("b.sated", 'import "./common/types.sated" as t;\nfn same(v:t.Item)->u8{v.x}')
        root = self.file("r.sated", 'import "lib/a.sated" as a; import "b.sated" as b;\n'
                                   'fn same()->u8{10} fn f()->u8{same()+b.same(a.same())}')
        mods = load_project(root)
        self.assertEqual(len(mods.sources), 4)
        self.assertEqual(Machine(mods).invoke(mods["f"], []), 13)
        self.assertEqual(self.cli(["run", root, "f"]), "13\n")
        self.cli(["build", root, "f", "-o", self.work / "sum"])
        self.assertEqual(subprocess.check_output([self.work / "sum"]), b"13\n")
        self.assertIn("PASS f", self.cli(["verify", root]))
        self.assertIn("unknown entry", self.cli(["run", root, "a.t.Item"], 2))
        self.file("b.sated", 'record Item(x:u8) fn same(v:Item)->u8{v.x}')
        self.assertIn("expected b.sated::Item, found common/types.sated::Item",
                      self.cli(["check", root], 2))

    def test_cycles_and_missing_import_location(self):
        root = self.file("r.sated", 'import "lib/a.sated" as a; fn main()->u8{a.n()}')
        self.file("lib/a.sated", '\nimport "../r.sated" as r; fn n()->u8{0}')
        self.assertIn('lib/a.sated:2:8: import cycle: r.sated -> lib/a.sated -> r.sated',
                      self.cli(["check", root], 2))
        self.file("lib/a.sated", 'import "./a.sated" as self; fn n()->u8{0}')
        self.assertIn('lib/a.sated -> lib/a.sated', self.cli(["check", root], 2))
        self.file("lib/a.sated", '\nimport "gone.sated" as q; fn n()->u8{0}')
        self.assertIn("lib/a.sated:2:8: module not found: lib/gone.sated", self.cli(["check", root], 2))

    def test_source_locations_in_both_backends(self):
        lib = self.file('lib/count.sated', 'fn n(x:u8)->u8 {\n    x + 1\n}\n')
        root = self.file('r.sated', 'import "lib/count.sated" as c; fn f(x:u8)->u8{c.n(x)}')
        err = self.cli(["run", root, "f", "255"], 1)
        self.assertEqual(err, 'lib/count.sated:2:7: u8 overflow\n')
        self.assertIn('lib/count.sated:2:7: COUNTEREXAMPLE', self.cli(["verify", root, "f"], 1))
        app = self.work / "app-bin"
        self.cli(["build", root, "f", "-o", app])
        proc = subprocess.run([app, '255'], text=True, capture_output=True)
        self.assertEqual((proc.returncode, proc.stderr), (1, err))
        lib.write_text('fn n(x:u8)->u8 {\n    true\n}')
        self.assertIn('lib/count.sated:2:5: expected u8, found bool', self.cli(["check", root], 2))
        lib.write_text('fn n(x:u8)->u8 {\n    @\n}')
        self.assertIn('lib/count.sated:2:5:', self.cli(["check", root], 2))

    def test_alias_and_export_errors(self):
        self.file("dep.sated", "fn v()->u8{3}")
        for fragment, message in [
                ('import "dep.sated" as d; fn x()->u8{0}', "duplicate import alias"),
                ('fn x(d:u8)->u8{d}', "conflicts with import alias"),
                ('fn x()->u8{d.missing()}', "no such export"),
                ('fn x()->u8{v()}', "unknown function"),
                ('fn x()->u8{x()}', "recursive call cycle"),
                ('fn x()->u8{0} import "dep.sated" as late;', "expected 'fn'")]:
            with self.subTest(fragment=fragment), self.assertRaisesRegex(SatedError, message):
                load_project(self.file("r.sated", 'import "dep.sated" as d; '+fragment))

    def test_shared_type_through_symlink_and_qualified_variant_constructor(self):
        types = self.file("módels.sated", "record Box(x:u8) variant V(ok:Box,err:text)")
        (self.project / "other.sated").symlink_to(types)
        root = self.file("r.sated", 'import "módels.sated" as a; import "other.sated" as b; '
                                   'fn f()->b.V{a.V.ok(b.Box(17))}')
        self.assertEqual(len(load_project(root).sources), 2)
        self.assertEqual(self.cli(["run", root, "f"]), '{"ok":{"x":17}}\n')
        binary = self.work / "models"
        self.cli(["build", root, "f", "-o", binary])
        self.assertEqual(subprocess.check_output([binary]), b'{"ok":{"x":17}}\n')

    def test_imported_sources_cannot_be_overwritten(self):
        lib = self.file("dep.sated", "fn v()->u8{3}")
        src = lib.read_bytes()
        root = self.file("r.sated", 'import "dep.sated" as d; fn x()->u8{d.v()}')
        link = self.project / "alias"
        os.link(lib, link)
        for out in (lib, link):
            self.assertIn("different", self.cli(["build", root, "x", "-o", out], 2))
            self.assertEqual(lib.read_bytes(), src)
