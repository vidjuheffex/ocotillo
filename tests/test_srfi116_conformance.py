"""Run the pinned SRFI 116 tests and independent contracts."""

from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries

HERE = Path(__file__).resolve().parent / "srfi116"
EXPORTS = set("""iq
          ipair ilist xipair ipair* make-ilist ilist-copy ilist-tabulate iiota
          ipair?
          proper-ilist? ilist? dotted-ilist? not-ipair? null-ilist? ilist=
          icar icdr ilist-ref
          ifirst isecond ithird ifourth ififth isixth iseventh ieighth ininth itenth
          icaar icadr icdar icddr
          icaaar icaadr icadar icaddr icdaar icdadr icddar icdddr
          icaaaar icaaadr icaadar icaaddr icadaar icadadr icaddar icadddr
          icdaaar icdaadr icdadar icdaddr icddaar icddadr icdddar icddddr
          icar+icdr itake idrop ilist-tail
          itake-right idrop-right isplit-at ilast last-ipair
          ilength iappend iconcatenate ireverse iappend-reverse
          izip iunzip1 iunzip2 iunzip3 iunzip4 iunzip5
          icount imap ifor-each ifold iunfold ipair-fold ireduce
          ifold-right iunfold-right ipair-fold-right ireduce-right
          iappend-map ipair-for-each ifilter-map imap-in-order
          ifilter ipartition iremove imember imemq imemv
          ifind ifind-tail iany ievery
          ilist-index itake-while idrop-while ispan ibreak
          idelete idelete-duplicates
          iassoc iassq iassv ialist-cons ialist-delete
          replace-icar replace-icdr
          pair->ipair ipair->pair list->ilist ilist->list
          tree->itree itree->tree gtree->itree gtree->tree
          iapply
          ipair-comparator ilist-comparator
          make-ilist-comparator make-improper-ilist-comparator
          make-ipair-comparator make-icar-comparator make-icdr-comparator""".split())


class SRFI116Conformance(unittest.TestCase):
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
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(), "0c995f436e59f89f8cebfebd90b09635f5f2873a")
        source = data.decode("utf-8")
        source = re.sub(r"^\((?:use|include) .*\n", "", source, flags=re.M)
        source = re.sub(r'^\s*\(test-group ("[^"]+")\s*$', r"(test-begin \1)", source, flags=re.M)
        source = re.sub(r"^\s*\)\s*; end ([^\n]*)", "(test-end)", source, flags=re.M)
        source = source.replace("(test-exit)", "").replace("(test ", "(test-equal ")
        self.run_scheme("(import (scheme base) (srfi 116) (srfi 64))\n" + source)

    def test_contracts(self):
        self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))

    def test_exports(self):
        original = libraries.load(("srfi", 116)).__scheme_exports__
        facade = libraries.load(("scheme", "ilist")).__scheme_exports__
        # Syntax exports are carried separately from runtime bindings and
        # exercised by the Scheme contracts and upstream suite.
        runtime_exports = EXPORTS - {"iq"}
        self.assertEqual(set(original), runtime_exports)
        self.assertEqual(set(facade), runtime_exports)
        for name in runtime_exports:
            self.assertIs(original[name], facade[name])
