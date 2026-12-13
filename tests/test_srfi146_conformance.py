"""Run both pinned SRFI 146 suites, contracts and facade checks."""
from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi146"
ORDERED = set("""mapping mapping-unfold mapping/ordered mapping-unfold/ordered mapping? mapping-contains? mapping-empty? mapping-disjoint? mapping-ref mapping-ref/default mapping-key-comparator mapping-adjoin mapping-adjoin! mapping-set mapping-set! mapping-replace mapping-replace! mapping-delete mapping-delete! mapping-delete-all mapping-delete-all! mapping-intern mapping-intern! mapping-update mapping-update! mapping-update/default mapping-update!/default mapping-pop mapping-pop! mapping-search mapping-search! mapping-size mapping-find mapping-count mapping-any? mapping-every? mapping-keys mapping-values mapping-entries mapping-map mapping-map->list mapping-for-each mapping-fold mapping-filter mapping-filter! mapping-remove mapping-remove! mapping-partition mapping-partition! mapping-copy mapping->alist alist->mapping alist->mapping! alist->mapping/ordered alist->mapping/ordered! mapping=? mapping<? mapping>? mapping<=? mapping>=? mapping-union mapping-intersection mapping-difference mapping-xor mapping-union! mapping-intersection! mapping-difference! mapping-xor! make-mapping-comparator mapping-comparator mapping-min-key mapping-max-key mapping-min-value mapping-max-value mapping-key-predecessor mapping-key-successor mapping-range= mapping-range< mapping-range> mapping-range<= mapping-range>= mapping-range=! mapping-range<! mapping-range>! mapping-range<=! mapping-range>=! mapping-split mapping-catenate mapping-catenate! mapping-map/monotone mapping-map/monotone! mapping-fold/reverse comparator? mapping-min-entry mapping-max-entry mapping-split!""".split())
HASHED = set("""hashmap hashmap-unfold hashmap? hashmap-contains? hashmap-empty? hashmap-disjoint? hashmap-ref hashmap-ref/default hashmap-key-comparator hashmap-adjoin hashmap-adjoin! hashmap-set hashmap-set! hashmap-replace hashmap-replace! hashmap-delete hashmap-delete! hashmap-delete-all hashmap-delete-all! hashmap-intern hashmap-intern! hashmap-update hashmap-update! hashmap-update/default hashmap-update!/default hashmap-pop hashmap-pop! hashmap-search hashmap-search! hashmap-size hashmap-find hashmap-count hashmap-any? hashmap-every? hashmap-keys hashmap-values hashmap-entries hashmap-map hashmap-map->list hashmap-for-each hashmap-fold hashmap-filter hashmap-filter! hashmap-remove hashmap-remove! hashmap-partition hashmap-partition! hashmap-copy hashmap->alist alist->hashmap alist->hashmap! hashmap=? hashmap<? hashmap>? hashmap<=? hashmap>=? hashmap-union hashmap-intersection hashmap-difference hashmap-xor hashmap-union! hashmap-intersection! hashmap-difference! hashmap-xor! make-hashmap-comparator hashmap-comparator comparator?""".split())


class SRFI146Conformance(unittest.TestCase):
    def run_scheme(self, root, source):
        path = root / "suite.scm"
        path.write_text(source, encoding="utf-8")
        run = subprocess.run(
            [sys.executable, "-m", "ocotillo", "--library-path", str(root), str(path)],
            cwd=root, capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertRegex(run.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def upstream(self, filename, blob, library, comparator):
        data = (HERE / filename).read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), blob)
        source = data.decode("utf-8")
        source = source.replace("(srfi 8)", "")
        receive = ("(define-syntax receive (syntax-rules () "
                   "((_ formals producer body ...) "
                   "(call-with-values (lambda () producer) (lambda formals body ...)))))")
        source = source.replace("  (begin\n", "  (begin\n    " + receive + "\n", 1)
        # The original suite relied on pre-erratum automatic registration.
        source = source.replace("(define (run-tests)", "(define (run-tests)\n"
                                f"      (comparator-register-default! {comparator})", 1)
        # SRFI 64's name is the optional third-argument form of test-error.
        source = re.sub(r'\(test-error\s+"[^"]*"', "(test-error", source)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ("srfi146_hash_test.sld" if "hash" in library else "srfi146_test.sld")).write_text(
                source, encoding="utf-8")
            self.run_scheme(root, f"(import (scheme base) {library})\n(run-tests)\n")

    def test_ordered_upstream(self):
        self.upstream("ordered-upstream.sld", "e1804c30ee1e3c5a1cfbf0fa60ed382f2326dfdf",
                      "(srfi 146 test)", "mapping-comparator")

    def test_hash_upstream(self):
        self.upstream("hash-upstream.sld", "e11028f203516ea8c8e34667c33f81fa15c9f99a",
                      "(srfi 146 hash test)", "hashmap-comparator")

    def test_contracts(self):
        with TemporaryDirectory() as directory:
            self.run_scheme(Path(directory), (HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        for spec, facade, names in (
            (("srfi", 146), ("scheme", "mapping"), ORDERED),
            (("srfi", 146, "hash"), ("scheme", "mapping", "hash"), HASHED),
        ):
            a = libraries.load(spec).__scheme_exports__
            b = libraries.load(facade).__scheme_exports__
            self.assertEqual(set(a), names)
            self.assertEqual(set(b), names)
            for name in names:
                self.assertIs(a[name], b[name])
