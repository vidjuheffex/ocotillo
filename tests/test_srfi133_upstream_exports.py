"""Run the pinned upstream SRFI 133 suite through Ocotillo's CLI."""
from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class SRFI133UpstreamTests(unittest.TestCase):
    def test_upstream(self):
        data = (Path(__file__).parent / "srfi133" / "upstream.scm").read_bytes()
        self.assertEqual(
            sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
            "47690fb917a6d0466672a3ea7b7cde017a4f8a98",
        )
        source = data.decode("utf-8")
        # Preserve all assertions; use lexical scopes for test groups containing
        # definitions and SRFI 64 for reporting.
        source = source[source.index('(test-group "vectors"'):]
        source = re.sub(r'\(test-group "[^"]+"', '(let ()', source)
        # The upstream harness treats any non-false value as success.
        # SRFI 64's test-assert uses an equality assertion in Ocotillo.
        source = source.replace("(test-assert ", "(upstream-assert ")
        source = source.replace("(test-exit)", '(test-end "srfi-133 upstream")')
        source = (
            "(import (scheme base) (srfi 133) (rename (srfi 64) (test-equal test)))\n"
            '(define-syntax upstream-assert (syntax-rules () '
            '((_ expr) (test-assert (if expr #t #f)))))\n'
            '(test-begin "srfi-133 upstream")\n' + source
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(path)],
                capture_output=True, text=True, timeout=180,
            )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertRegex(
            output,
            r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed",
        )
