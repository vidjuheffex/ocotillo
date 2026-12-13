"""SRFI 143 published tests, range/carry contracts and facade identity."""
from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi143"
EXPORTS = set("fx-width fx-greatest fx-least fixnum? fx=? fx<? fx>? fx<=? fx>=? fxzero? fxpositive? fxnegative? fxodd? fxeven? fxmax fxmin fx+ fx- fxneg fx* fxquotient fxremainder fxabs fxsquare fxsqrt fx+/carry fx-/carry fx*/carry fxnot fxand fxior fxxor fxlength fxif fxarithmetic-shift fxarithmetic-shift-left fxarithmetic-shift-right fxbit-count fxbit-set? fxcopy-bit fxfirst-set-bit fxbit-field fxbit-field-rotate fxbit-field-reverse".split())


class SRFI143Tests(unittest.TestCase):
    def run_scheme(self, source):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "suite.scm"
            path.write_text(source, encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(path)], cwd=directory,
                capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertRegex(run.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_upstream(self):
        data = (HERE / "upstream.scm").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), "659b53f310426fe455c83c175fc1d91b3c74816a")
        source = data.decode("utf-8")
        source = source[source.index('(test-group "fixnum"'):]
        source = source.replace("(test-exit)", "")
        for name, index in (("163", 10000), ("167", 1000)):
            source = source.replace(
                f'(test "test-{name}" #t (fxbit-set? {index} -1))',
                f'(test-error "test-{name}: invalid index" (fxbit-set? {index} -1))',
            )
        source = re.sub(r"\(test(?=\s)", "(test-equal", source)
        self.run_scheme('(import (scheme base) (srfi 143) (srfi 64))\n'
                        '(test-begin "upstream SRFI 143")\n' + source +
                        '\n(test-end "upstream SRFI 143")\n')

    def test_contracts(self):
        self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        a = libraries.load(("srfi", 143)).__scheme_exports__
        b = libraries.load(("scheme", "fixnum")).__scheme_exports__
        self.assertEqual(set(a), EXPORTS)
        self.assertEqual(set(b), EXPORTS)
        for key in EXPORTS:
            self.assertIs(a[key], b[key])
