"""Run the R7RS upstream test port and SRFI 41 contracts."""

from hashlib import sha1
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi41"
EXPORTS = set("""define-stream list->stream port->stream stream stream->list stream-append stream-concat stream-constant stream-drop stream-drop-while stream-filter stream-fold stream-for-each stream-from stream-iterate stream-length stream-let stream-map stream-match _ stream-of stream-range stream-ref stream-reverse stream-scan stream-take stream-take-while stream-unfold stream-unfolds stream-zip stream-null stream-cons stream? stream-null? stream-pair? stream-car stream-cdr stream-lambda""".split())


class SRFI41Conformance(unittest.TestCase):
    def run_scheme(self, source, library=None):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            if library is not None:
                path = root / "srfi" / "41" / "test.sld"
                path.parent.mkdir(parents=True)
                path.write_text(library, encoding="utf-8")
            path = root / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", "--library-path", directory, str(path)],
                cwd=directory, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_upstream(self):
        data = (HERE / "upstream.sld").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), "6cd2df20bfd3f91dbe94a3ba7740c95a45aa02f8")
        source = data.decode("utf-8").replace("(chibi test)", "(srfi 64)")
        import re
        source = re.sub(r"\(test(?=\s)", "(test-equal", source)
        self.run_scheme("(import (scheme base) (srfi 41 test))\n(run-tests)", source)

    def test_contracts(self):
        self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        original = libraries.load(("srfi", 41)).__scheme_exports__
        facade = libraries.load(("scheme", "stream")).__scheme_exports__
        # Syntax exports are carried separately from runtime bindings and
        # exercised by the Scheme contracts and upstream suite.
        runtime_exports = EXPORTS - {"define-stream", "stream", "stream-let", "stream-lambda", "stream-of", "stream-cons", "_", "stream-match"}
        self.assertEqual(set(original), runtime_exports)
        self.assertEqual(set(facade), runtime_exports)
        for name in runtime_exports:
            self.assertIs(original[name], facade[name])
