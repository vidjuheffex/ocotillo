"""Pinned formatting suites and distinct SRFI 159/166 state contracts."""
from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent


class FormattingConformance(unittest.TestCase):
    def run_scheme(self, root, source):
        path = root / "suite.scm"
        path.write_text(source, encoding="utf-8")
        run = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--library-path", str(root), str(path)],
            cwd=root, capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertRegex(run.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def fixture(self, n, filename, blob):
        data = (HERE / f"srfi{n}" / filename).read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), blob)
        return data.decode("utf-8")

    def test_upstream166(self):
        source = self.fixture(166, "upstream.sld", "8a9e72e5bcd2a16d09e0c76535d1bcbe13c4d859")
        source = source.replace("(chibi test)", "(srfi 64)")
        # Chibi calls its complex-number feature "complex"; Ocotillo
        # advertises the R7RS feature "exact-complex". Run those cases
        # rather than expanding an empty cond-expand body.
        source = source.replace("(complex\n", "(exact-complex\n")
        source = re.sub(r"\(test(?=\s)", "(test-equal", source)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "srfi166_test.sld").write_text(source, encoding="utf-8")
            self.run_scheme(root, "(import (scheme base) (srfi 166 test))\n(run-tests)\n")

    def test_upstream159(self):
        source = self.fixture(159, "upstream.scm", "fd9699f3e56aee248d3a1be962b514ca7554f3a3")
        start = source.index("(cond-expand")
        end = source.index("(define-syntax test-pretty", start)
        source = source[:start] + (
            "(import (srfi 64) (only (ocotillo show columns) show-columns))\n"
        ) + source[end:]
        source = source.replace("(complex\n", "(exact-complex\n")
        source = re.sub(r"\(test(?=\s)", "(test-equal", source)
        with TemporaryDirectory() as directory:
            self.run_scheme(Path(directory), source)

    def test_contracts(self):
        for n in (159, 166):
            with self.subTest(srfi=n), TemporaryDirectory() as directory:
                source = (HERE / f"srfi{n}" / "contracts.scm").read_text(encoding="utf-8")
                self.run_scheme(Path(directory), source)

    def test_exports(self):
        for n, facade in ((159, ("scheme", "show")), (166, None)):
            expected = set((HERE / f"srfi{n}" / "exports.txt").read_text().splitlines())
            aggregate = libraries.load(("srfi", n))
            actual = set(aggregate.__scheme_exports__) | set(aggregate.__scheme_macros__)
            self.assertEqual(actual, expected)
            self.assertEqual(set(aggregate.__scheme_macros__), {"fn", "with", "with!"})
            if facade is not None:
                adopted = libraries.load(facade)
                self.assertEqual(set(adopted.__scheme_exports__) | set(adopted.__scheme_macros__), expected)
                for name, value in aggregate.__scheme_exports__.items():
                    self.assertIs(adopted.__scheme_exports__[name], value)
