"""SRFI 101 upstream suite and persistent representation contracts."""

from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi101"
EXPORTS = dict([["quote","rquote"],["pair?","rpair?"],["cons","rcons"],["car","rcar"],["cdr","rcdr"],["caar","rcaar"],["cadr","rcadr"],["cddr","rcddr"],["cdar","rcdar"],["caaar","rcaaar"],["caadr","rcaadr"],["caddr","rcaddr"],["cadar","rcadar"],["cdaar","rcdaar"],["cdadr","rcdadr"],["cdddr","rcdddr"],["cddar","rcddar"],["caaaar","rcaaaar"],["caaadr","rcaaadr"],["caaddr","rcaaddr"],["caadar","rcaadar"],["cadaar","rcadaar"],["cadadr","rcadadr"],["cadddr","rcadddr"],["caddar","rcaddar"],["cdaaar","rcdaaar"],["cdaadr","rcdaadr"],["cdaddr","rcdaddr"],["cdadar","rcdadar"],["cddaar","rcddaar"],["cddadr","rcddadr"],["cddddr","rcddddr"],["cdddar","rcdddar"],["null?","rnull?"],["list?","rlist?"],["list","rlist"],["make-list","make-rlist"],["length","rlength"],["length<=?","rlength<=?"],["append","rappend"],["reverse","rreverse"],["list-tail","rlist-tail"],["list-ref","rlist-ref"],["list-set","rlist-set"],["list-ref/update","rlist-ref/update"],["map","rmap"],["for-each","rfor-each"],["random-access-list->linear-access-list","rlist->list"],["linear-access-list->random-access-list","list->rlist"]])


class SRFI101Conformance(unittest.TestCase):
    def run_scheme(self, source, library=None):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            if library is not None:
                (root / "srfi101_test.sld").write_text(library, encoding="utf-8")
            path = root / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(path)], cwd=root,
                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_upstream(self):
        data = (HERE / "upstream.sld").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), "ea7b597f111e632a94f3cd48e596805ea4009581")
        source = data.decode("utf-8").replace("(chibi test)", "(srfi 64)")
        source = re.sub(r"\(test(?=\s)", "(test-equal", source)
        source = source.replace("(test-not ", "(test-equal #f ")
        self.run_scheme("(import (scheme base) (srfi 101 test))\n(run-tests)\n", source)

    def test_contracts(self):
        self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        original = libraries.load(("srfi", 101)).__scheme_exports__
        facade = libraries.load(("scheme", "rlist")).__scheme_exports__
        runtime_exports = {name: alias for name, alias in EXPORTS.items() if name != "quote"}
        self.assertEqual(set(original), set(runtime_exports))
        self.assertEqual(set(facade), set(runtime_exports.values()))
        for name, alias in runtime_exports.items():
            self.assertIs(original[name], facade[alias])

    def test_compressed_storage(self):
        from ocotillo.runtime.random_access_lists import make_rlist, rlist_ref, rlist_set, rlength

        value = make_rlist(10**12, 7)
        self.assertEqual(rlength(value), 10**12)
        self.assertEqual(rlist_ref(value, 10**12 - 1), 7)
        changed = rlist_set(value, 10**12 - 1, 8)
        self.assertEqual(rlist_ref(changed, 10**12 - 1), 8)
        self.assertEqual(rlist_ref(value, 10**12 - 1), 7)
