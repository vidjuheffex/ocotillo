"""Run the pinned upstream SRFI 64 meta-tests without modifying upstream source."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


class SRFI64Conformance(unittest.TestCase):
    def run_scheme(self, source):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "suite.scm"
            file.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(file)], cwd=directory,
                text=True, capture_output=True, timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_upstream_meta_tests(self):
        source = (HERE / "srfi64" / "srfi-64-test.scm").read_text(encoding="utf-8")
        # The upstream reference has two known-failure markers for bugs we
        # intend to fix: skipped groups not counted, and short-circuiting
        # selectors in test-apply. Require the unchanged assertions to pass.
        markers = ("(test-expect-fail 1) ;; ???",
                   "(test-expect-fail 1) ;; depends on all test-match-nth being called.")
        for marker in markers:
            self.assertEqual(source.count(marker), 1)
            source = source.replace(marker, "; adapter: require this upstream assertion to pass")
        output = self.run_scheme(
            "(import (scheme base) (scheme process-context) (srfi 64))\n"
            + source + "\n(exit (test-exit-code))\n")
        self.assertRegex(output, r"%%%% Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, "
                                 r"0 expected failed, 0 unexpected passed")

    def test_runner_contracts(self):
        source = (HERE / "srfi64" / "contracts.scm").read_text(encoding="utf-8")
        output = self.run_scheme(source)
        self.assertIn("SRFI64-CONTRACTS OK", output)
        self.assertRegex(output, r"0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_portable_comparison(self):
        source = (HERE / "srfi64" / "portable.scm").read_text(encoding="utf-8")
        output = self.run_scheme(source)
        self.assertIn("SRFI64-PORTABLE OK", output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
