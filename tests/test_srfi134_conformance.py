"""SRFI 134 reference suite, additional contracts, and facade parity."""
from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi134"
EXPORTS = set("""ideque ideque-tabulate ideque-unfold ideque-unfold-right
          ideque? ideque-empty? ideque= ideque-any ideque-every
          ideque-front ideque-back ideque-add-front ideque-add-back
          ideque-remove-front ideque-remove-back
          ideque-ref ideque-take ideque-take-right ideque-drop ideque-drop-right
          ideque-split-at ideque-length ideque-append ideque-reverse
          ideque-count ideque-zip ideque-map ideque-filter-map
          ideque-for-each ideque-for-each-right ideque-fold ideque-fold-right
          ideque-append-map ideque-filter ideque-remove ideque-partition
          ideque-find ideque-find-right ideque-take-while ideque-take-while-right
          ideque-drop-while ideque-drop-while-right ideque-span ideque-break
          list->ideque ideque->list generator->ideque ideque->generator""".split())


class SRFI134Conformance(unittest.TestCase):
    def run_scheme(self, source):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(path)], cwd=directory,
                capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_upstream(self):
        data = (HERE / "upstream.scm").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), "bdbb11a183f384fa3e8dcecc3abbc63733c968d4")
        source = data.decode("utf-8")
        body = source[source.index('(test-group "ideque"'):]
        body = re.sub(r"\(test(?=\s)", "(test-equal", body)
        self.run_scheme(
            "(import (scheme base) (scheme char) (srfi 1) (srfi 64) (srfi 134) (srfi 158))\n"
            "(define-syntax receive (syntax-rules () ((_ binds producer body ...) "
            "(call-with-values (lambda () producer) (lambda binds body ...)))))\n"
            '(test-begin "upstream SRFI 134")\n' + body + '\n(test-end "upstream SRFI 134")\n'
        )

    def test_contracts(self):
        self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        a = libraries.load(("srfi", 134)).__scheme_exports__
        b = libraries.load(("scheme", "ideque")).__scheme_exports__
        self.assertEqual(set(a), EXPORTS)
        self.assertEqual(set(b), EXPORTS)
        for name in EXPORTS:
            self.assertIs(a[name], b[name])
