"""Portable upstream regex suite and Unicode grapheme conformance."""
from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries
from ocotillo.runtime.regexp_support import grapheme_boundary

HERE = Path(__file__).resolve().parent / "srfi115"
EXPORTS = set("regexp regexp? valid-sre? rx regexp->sre char-set->sre regexp-matches regexp-matches? regexp-search regexp-replace regexp-replace-all regexp-match->list regexp-fold regexp-extract regexp-split regexp-partition regexp-match? regexp-match-count regexp-match-submatch regexp-match-submatch-start regexp-match-submatch-end".split())


class SRFI115Tests(unittest.TestCase):
    def fixture(self, name, blob):
        data = (HERE / name).read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), blob)
        return data.decode("utf-8")

    def run_scheme(self, root, source):
        path = root / "suite.scm"
        path.write_text(source, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--library-path", str(root), str(path)],
            cwd=root, capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_upstream(self):
        source = self.fixture("upstream.sld", "75287c68ae43e6fc0da4ec68c44d6a1614b691d7")
        # The fixture does not use SRFI 130 cursor procedures.
        start = source.index("  (import (scheme base)")
        end = source.index("  (begin\n    (define (run-tests)", start)
        source = source[:start] + (
            "  (import (scheme base) (scheme char) (scheme file) (scheme write)\n"
            "          (srfi 115) (srfi 64))\n"
        ) + source[end:]
        source = re.sub(r"\(test(?=\s)", "(test-equal", source)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "srfi115_test.sld").write_text(source, encoding="utf-8")
            self.run_scheme(root, "(import (scheme base) (srfi 115 test))\n(run-tests)\n")

    def test_contracts(self):
        with TemporaryDirectory() as directory:
            self.run_scheme(Path(directory), (HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_unicode_grapheme_boundaries(self):
        source = self.fixture("GraphemeBreakTest.txt", "e1215547c58f959a0eec9928e1915901c168f6a9")
        count = 0
        for line in source.splitlines():
            data = line.split("#", 1)[0].split()
            if not data:
                continue
            text = "".join(chr(int(code, 16)) for code in data[1::2])
            expected = [i for i, marker in enumerate(data[::2]) if marker == "÷"]
            with self.subTest(case=line):
                actual = [i for i in range(len(text) + 1)
                          if grapheme_boundary(text, 0, i, len(text))]
                self.assertEqual(actual, expected)
            count += 1
        self.assertGreater(count, 500)

    def test_exports(self):
        a = libraries.load(("srfi", 115))
        b = libraries.load(("scheme", "regex"))
        self.assertEqual(set(a.__scheme_macros__), {"rx"})
        self.assertEqual(set(b.__scheme_macros__), {"rx"})
        self.assertEqual(set(a.__scheme_exports__), EXPORTS - {"rx"})
        self.assertEqual(set(b.__scheme_exports__), EXPORTS - {"rx"})
        for name in EXPORTS - {"rx"}:
            self.assertIs(a.__scheme_exports__[name], b.__scheme_exports__[name])
