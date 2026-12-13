"""SRFI 101 upstream suite and persistent representation contracts."""

from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ocotillo import libraries
from ocotillo.runtime.base_runtime import eq_q, eqv_q

HERE = Path(__file__).resolve().parent / "srfi101"
EXPORTS = dict([["equal?","requal?"],["quote","rquote"],["pair?","rpair?"],["cons","rcons"],["car","rcar"],["cdr","rcdr"],["caar","rcaar"],["cadr","rcadr"],["cddr","rcddr"],["cdar","rcdar"],["caaar","rcaaar"],["caadr","rcaadr"],["caddr","rcaddr"],["cadar","rcadar"],["cdaar","rcdaar"],["cdadr","rcdadr"],["cdddr","rcdddr"],["cddar","rcddar"],["caaaar","rcaaaar"],["caaadr","rcaaadr"],["caaddr","rcaaddr"],["caadar","rcaadar"],["cadaar","rcadaar"],["cadadr","rcadadr"],["cadddr","rcadddr"],["caddar","rcaddar"],["cdaaar","rcdaaar"],["cdaadr","rcdaadr"],["cdaddr","rcdaddr"],["cdadar","rcdadar"],["cddaar","rcddaar"],["cddadr","rcddadr"],["cddddr","rcddddr"],["cdddar","rcdddar"],["null?","rnull?"],["list?","rlist?"],["list","rlist"],["make-list","make-rlist"],["length","rlength"],["length<=?","rlength<=?"],["append","rappend"],["reverse","rreverse"],["list-tail","rlist-tail"],["list-ref","rlist-ref"],["list-set","rlist-set"],["list-ref/update","rlist-ref/update"],["map","rmap"],["for-each","rfor-each"],["random-access-list->linear-access-list","rlist->list"],["linear-access-list->random-access-list","list->rlist"]])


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
        original_module = libraries.load(("srfi", 101))
        facade_module = libraries.load(("scheme", "rlist"))
        original = original_module.__scheme_exports__
        facade = facade_module.__scheme_exports__
        self.assertEqual(set(original_module.__scheme_macros__), {"quote"})
        self.assertEqual(set(facade_module.__scheme_macros__), {"rquote"})
        self.assertIs(getattr(original_module._macro_, original_module.__scheme_macros__["quote"]),
                      getattr(facade_module._macro_, facade_module.__scheme_macros__["rquote"]))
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

    def test_all_suffixes_have_one_identity(self):
        from ocotillo.runtime.random_access_lists import (
            make_rlist, rappend, rcons, rlist, rlist_set, rlist_tail, rcdr,
        )

        for size in range(1, 96):
            for value in (rlist(*range(size)), make_rlist(size, 0),
                          rlist_set(make_rlist(size, 0), size // 2, 1),
                          rappend(rlist(*range(size)), rlist(100, 101)),
                          rcons(-1, make_rlist(size, 0))):
                # Fast path first, before walking the cdr chain.
                tail = rlist_tail(value, size // 2)
                current = value
                for index in range(size):
                    self.assertTrue(eq_q(rlist_tail(value, index), current))
                    if index == size // 2:
                        self.assertTrue(eqv_q(tail, current))
                    current = rcdr(current)
                self.assertTrue(eq_q(rlist_tail(value, size), current))

    def test_shared_compressed_tail_concurrency(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from ocotillo.runtime.random_access_lists import make_rlist, rlist_tail, rcdr

        root = make_rlist(2**40 - 1, 7)
        count = 8
        gate = Barrier(count)

        def get_tail(worker):
            gate.wait(timeout=10)
            return rcdr(root) if worker % 2 else rlist_tail(root, 1)

        with ThreadPoolExecutor(max_workers=count) as pool:
            tails = list(pool.map(get_tail, range(count)))
        for tail in tails:
            self.assertTrue(eq_q(tail, tails[0]))
        far = rlist_tail(root, 10**12)
        self.assertTrue(eq_q(far, rlist_tail(root, 10**12)))
        self.assertTrue(eqv_q(rcdr(far), rlist_tail(root, 10**12 + 1)))

    def test_quoted_graph_conversion(self):
        from ocotillo.runtime.pairs import Pair
        from ocotillo.runtime.random_access_lists import literal_to_rlist, rlist_ref, rcdr

        pair = Pair(None, ())
        pair.car = pair
        converted = literal_to_rlist(pair)
        self.assertIs(converted.car, converted)
        vector = []
        pair = Pair(vector, ())
        vector.append(pair)
        result = literal_to_rlist(vector)
        self.assertIs(result[0].car, result)
        pair.cdr = pair
        cycle = literal_to_rlist(pair)
        self.assertIs(rcdr(cycle), cycle)
        self.assertIs(rlist_ref(cycle, 10**12), cycle.car)
        large = ()
        for n in range(20_000):
            large = Pair(n, large)
        converted = literal_to_rlist(large)
        self.assertEqual(rlist_ref(converted, 19_999), 0)
        self.assertEqual(rcdr(literal_to_rlist(Pair(1, 2))), 2)
