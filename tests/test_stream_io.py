"""Black-box conformance at the filesystem and standard-stream boundaries."""
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import unittest

from sated.checker import load
from sated.syntax import SatedError

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/attendance_file.sated"
GOOD = "José,260\r\nAyu,180\nBima,200".encode()
SUMMARY = b'{"rows":3,"total":640}\n'


class StreamIO(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.cli = [sys.executable, "-m", "sated"]
        cls.native = cls.root / "attendance"
        c = cls.root / "stream.c"
        c.write_bytes(subprocess.check_output(cls.cli + ["emit-c", SOURCE, "attendance"], cwd=ROOT))
        subprocess.run(["cc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        c, "-o", cls.native], check=True)
        cls.commands = [cls.cli + ["process", SOURCE, "attendance"], [cls.native]]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def both(self, extra, raw, expected_status, out, err):
        for base in self.commands:
            with self.subTest(backend=base[0], args=extra):
                proc = subprocess.run(base + extra, cwd=self.work, input=raw, capture_output=True,
                                      env={**os.environ, "PYTHONPATH": str(ROOT)})
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (expected_status, out, err))

    def test_files_stdin_stdout_and_atomic_replacement(self):
        self.both([], GOOD, 0, SUMMARY, b"")
        self.both(["-", "--output", "-"], b"", 0, b'{"rows":0,"total":0}\n', b"")
        source = self.work/"input data.txt"
        dest = self.work/"report.json"
        source.write_bytes(GOOD)
        self.both([source], None, 0, SUMMARY, b"")
        dest.write_bytes(b"previous report")
        self.both([source, "--output", dest], None, 0, b"", b"")
        self.assertEqual(dest.read_bytes(), SUMMARY)
        self.assertEqual(source.read_bytes(), GOOD)

    def test_data_failure_preserves_output_and_stops_at_first_error(self):
        dest = self.work/"report.json"
        for raw, error in [
                (b"A,1\nB,65536\nC,3", b'{"err":{"row":2,"field":"count","code":"invalid_u16"}}\n'),
                (b"A,65535\nB,1\ninvalid", b'{"err":{"row":2,"field":"total","code":"total_overflow"}}\n'),
                (b"A,1\n", None),
                (b"\n", b'{"err":{"row":1,"field":"row","code":"missing_comma"}}\n')]:
            if error is None:
                self.both([], raw, 0, b'{"rows":1,"total":1}\n', b"")
                continue
            dest.write_bytes(b"old")
            self.both(["--output", dest], raw, 1, b"", error)
            self.assertEqual(dest.read_bytes(), b"old")
        self.assertEqual(list(self.work.glob(".sated-report-*")), [])

    def test_utf8_and_line_boundaries(self):
        self.both([], b"A,0\nB\xff,0", 2, b"", b"input: row 2: invalid_utf8\n")
        for term in (b"", b"\n", b"\r\n"):
            self.both([], b"x"*65533+b",0"+term, 0, b'{"rows":1,"total":0}\n', b"")
            self.both([], b"x"*65534+b",0"+term, 2, b"", b"input: row 1: line_too_long\n")

    def test_io_failures_do_not_publish(self):
        dest = self.work/"out"
        dest.write_bytes(b"original")
        self.both(["absent", "--output", dest], None, 2, b"", b"input: cannot open file\n")
        self.both(["--output", "missing/out"], GOOD, 2, b"", b"output: write failed\n")
        self.both(["--output", self.work], GOOD, 2, b"", b"output: unsafe destination\n")
        source = self.work/"rows"
        source.write_bytes(GOOD)
        link = self.work/"hard-link"
        os.link(source, link)
        self.both([source, "--output", link], None, 2, b"", b"output: unsafe destination\n")
        symlink = self.work/"redirect"
        symlink.symlink_to(dest)
        self.both(["--output", symlink], GOOD, 2, b"", b"output: unsafe destination\n")
        self.assertEqual(source.read_bytes(), GOOD)
        self.assertEqual(dest.read_bytes(), b"original")

    def test_real_write_failure_and_failed_stdout(self):
        dest = self.work/"report"
        dest.write_bytes(b"old")
        for base in self.commands:
            # Make the temp-file write fail even for a privileged CI account.
            proc = subprocess.run([*base, "--output", dest], cwd=ROOT, input=GOOD,
                                  capture_output=True, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE,(1,1)))
            self.assertEqual((proc.returncode,proc.stdout,proc.stderr),(2,b"",b"output: write failed\n"))
            self.assertEqual(dest.read_bytes(), b"old")
            self.assertEqual(list(self.work.glob(".sated-report-*")), [])
            with open("/dev/full", "wb") as full:
                proc = subprocess.run(base, cwd=ROOT, input=GOOD, stdout=full, stderr=subprocess.PIPE)
            self.assertEqual((proc.returncode,proc.stderr),(2,b"output: write failed\n"))

    def test_generic_reducer_owns_text_across_rows_and_accepts_nul(self):
        src = self.work/"last.sated"
        src.write_text('record Pair(first:text,last:text) variant V(err:text,ok:Pair) '
                       'fn init()->Pair{Pair("","")} '
                       'fn step(s:Pair,line:text,row:u16)->V{V.ok(Pair(s.last,line))} '
                       'stream last from init using step;')
        exe = self.work/"last"
        subprocess.run(self.cli+["build",src,"last","-o",exe],cwd=ROOT,check=True,capture_output=True)
        raw="ignored\n🦊\na\0b".encode()
        for cmd in (self.cli+["process",src,"last"],[exe]):
            self.assertEqual(subprocess.check_output(cmd,cwd=ROOT,input=raw),
                             '{"first":"🦊","last":"a\\u0000b"}\n'.encode())

    def test_row_number_limit(self):
        src = self.work/"counter.sated"
        src.write_text('variant V(ok:u16,err:text) fn zero()->u16{0u16} '
                       'fn step(s:u16,line:text,row:u16)->V{V.ok(row)} stream count from zero using step;')
        exe = self.work/"counter"
        subprocess.run(self.cli+["build",src,"count","-o",exe],cwd=ROOT,check=True,capture_output=True)
        for cmd in (self.cli+["process",src,"count"], [exe]):
            for rows, expected in [(65535,(0,b"65535\n",b"")), (65536,(2,b"",b"input: row 65536: too_many_rows\n"))]:
                proc = subprocess.run(cmd,cwd=ROOT,input=b"\n"*rows,capture_output=True)
                self.assertEqual((proc.returncode,proc.stdout,proc.stderr),expected)

    def test_callback_signatures_and_collisions(self):
        shared = 'variant V(ok:u8,err:text) fn init()->u8{0} fn step(s:u8,t:text,r:u16)->V{V.ok(s)} '
        for decl in ('stream init from init using step;', 'stream s from nope using step;',
                     'stream s from init using nope;', 'stream s from step using step;',
                     'stream s from init using init;', 'stream s from init using step; fn s()->u8{0}'):
            with self.subTest(decl=decl), self.assertRaises(SatedError):
                load(shared+decl)
        with self.assertRaisesRegex(SatedError, 'variant with ok'):
            load(shared+'fn bad(s:u8,t:text,r:u16)->u8{s} stream s from init using bad;')

        src = self.work / "facade.sated"
        (self.work / "callbacks.sated").write_text(shared)
        src.write_text('import "callbacks.sated" as cb; stream count from cb.init using cb.step;')
        result = subprocess.run(self.cli + ["verify", src], cwd=ROOT, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"no local functions", result.stderr)
        for cmd in (["process", src, "count"], ["run", src, "cb.init"]):
            self.assertEqual(subprocess.check_output(self.cli + cmd, cwd=ROOT, input=b""), b"0\n")
