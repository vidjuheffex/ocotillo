"""Run the pinned SRFI 127 tests and independent contracts."""

from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi127"
EXPORTS = set("""generator->lseq lseq? lseq=? lseq-car lseq-first lseq-cdr lseq-rest lseq-ref lseq-take lseq-drop lseq-realize lseq->generator lseq-length lseq-append lseq-zip lseq-map lseq-for-each lseq-filter lseq-remove lseq-find lseq-find-tail lseq-take-while lseq-drop-while lseq-any lseq-every lseq-index lseq-member lseq-memq lseq-memv""".split())


class SRFI127Conformance(unittest.TestCase):
    def run_scheme(self, source):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run([sys.executable, "-m", "ocotillo", str(path)],
                                    cwd=directory, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_upstream(self):
        data = (HERE / "upstream.scm").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), "2eaf97f6128d46f4359a42da4c8481f167f1eae6")
        source = data.decode("utf-8")
        source = re.sub(r"^\((?:use|include) .*\n", "", source, flags=re.M)
        source = re.sub(r'^\s*\(test-group ("[^"]+")\s*$', r"(test-begin \1)", source, flags=re.M)
        source = re.sub(r"^\s*\)\s*; end ([^\n]*)", lambda m: f'(test-end "{m[1].strip()}")', source, flags=re.M)
        source = source.replace("(test-exit)", "").replace("(test ", "(test-equal ")
        self.run_scheme("(import (scheme base) (srfi 127) (srfi 64))\n" + source)

    def test_contracts(self):
        self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        original = libraries.load(("srfi", 127)).__scheme_exports__
        facade = libraries.load(("scheme", "lseq")).__scheme_exports__
        self.assertEqual(set(original), EXPORTS)
        self.assertEqual(set(facade), EXPORTS)
        for name in EXPORTS:
            self.assertIs(original[name], facade[name])
