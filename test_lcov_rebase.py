from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).with_name("lcov_rebase.py")


class RebaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for package in ("one", "two"):
            source = self.root / package / "src" / "core.js"
            source.parent.mkdir(parents=True)
            source.write_text("module.exports = 7;\n", encoding="utf-8")
        self.original = self.root / "input.info"
        self.dest = self.root / "rebased.info"

    def run_cli(self, package="one", output=None, extra=(), source=None):
        return subprocess.run([
            sys.executable, str(CLI), "--root", str(self.root), "--package", package,
            *extra, str(source or self.original), str(output or self.dest),
        ], capture_output=True, text=True)

    def test_preserves_metrics_and_line_endings(self):
        original = b"TN:demo\r\nSF:src\\core.js\r\nFN:1,call\r\nDA:1,2\r\nend_of_record"
        self.original.write_bytes(original)
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.dest.read_bytes(), original.replace(b"src\\core.js", b"one/src/core.js"))
        self.assertEqual(self.original.read_bytes(), original)

    def test_prevents_packages_with_same_source_name_from_colliding(self):
        self.original.write_bytes(b"SF:src/core.js\nDA:1,1\nend_of_record\n")
        other = self.root / "other.info"
        for package, output in (("one", self.dest), ("two", other)):
            result = self.run_cli(package, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"SF:{package}/src/core.js", output.read_text())

    def test_absolute_output(self):
        self.original.write_bytes(b"SF:src/core.js\nend_of_record\n")
        result = self.run_cli(extra=["--absolute"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"SF:{(self.root / 'one/src/core.js').resolve().as_posix()}", self.dest.read_text())

    def test_validates_all_records_before_writing(self):
        for second in ("../two/src/core.js", "src/missing.js", "C:/path/core.js", "/path/core.js"):
            with self.subTest(second=second):
                self.original.write_text(f"SF:src/core.js\nend_of_record\nSF:{second}\nend_of_record\n")
                self.assertEqual(self.run_cli().returncode, 1)
                self.assertFalse(self.dest.exists())

    def test_rejects_empty_and_incomplete_reports(self):
        for content in (b"TN:empty\n", b"SF:src/core.js\nDA:1,1\n"):
            self.original.write_bytes(content)
            self.assertEqual(self.run_cli().returncode, 1)
            self.assertFalse(self.dest.exists())

    def test_cannot_overwrite_input_or_other_file(self):
        content = b"SF:src/core.js\nend_of_record\n"
        self.original.write_bytes(content)
        self.dest.write_bytes(b"keep me")
        self.assertEqual(self.run_cli().returncode, 1)
        self.assertEqual(self.run_cli(output=self.original).returncode, 1)
        self.assertEqual(self.dest.read_bytes(), b"keep me")
        self.assertEqual(self.original.read_bytes(), content)

    @unittest.skipUnless(shutil.which("node"), "Node is needed for real coverage")
    def test_rebases_report_produced_by_node(self):
        package = self.root / "one"
        (package / "core.test.cjs").write_text(
            "require('node:test')('core',()=>require('node:assert/strict')"
            ".equal(require('./src/core.js'),7));\n", encoding="utf-8")
        proc = subprocess.run([
            "node", "--test", "--experimental-test-coverage", "--test-reporter=lcov",
            "--test-reporter-destination=" + str(self.original), "core.test.cjs",
        ], cwd=package, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("SF:src/core.js", self.original.read_text().replace("\\", "/"))
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SF:one/src/core.js", self.dest.read_text())
        for prefix in ("DA:", "LF:", "LH:"):
            entries = lambda report: [s for s in report.read_text().splitlines() if s.startswith(prefix)]
            self.assertEqual(entries(self.dest), entries(self.original))


if __name__ == "__main__":
    unittest.main()
