"""SRFI 124 API contracts and CPython GC behavior."""
import gc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from weakref import ref

from ocotillo import libraries
from ocotillo.runtime.base_runtime import eq_q
from ocotillo.runtime.ephemerons import (
    make_ephemeron, ephemeron_q, ephemeron_broken_q, ephemeron_key,
    ephemeron_datum, reference_barrier,
)
from ocotillo.runtime.immutable_pairs import IPair
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.random_access_lists import make_rlist, rlist_tail
from ocotillo.runtime.records import Record
from ocotillo.runtime.text import MutableString


class ProbeRecord(Record):
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


class SRFI124Conformance(unittest.TestCase):
    def test_exports(self):
        expected = set("make-ephemeron ephemeron? ephemeron-broken? ephemeron-key ephemeron-datum reference-barrier".split())
        original = libraries.load(("srfi", 124)).__scheme_exports__
        facade = libraries.load(("scheme", "ephemeron")).__scheme_exports__
        self.assertEqual(set(original), expected)
        self.assertEqual(set(facade), expected)
        for name in expected:
            self.assertIs(original[name], facade[name])

    def test_scheme_contracts(self):
        fixture = Path(__file__).resolve().parent / "srfi124" / "contracts.scm"
        with TemporaryDirectory() as directory:
            source = Path(directory) / "suite.scm"
            source.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(source)], cwd=directory,
                text=True, capture_output=True, timeout=120,
            )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertRegex(run.stdout, r"Summary: [1-9][0-9]* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed")

    def test_native_key_types_and_backreferences(self):
        constructors = (lambda: Pair(1, ()), lambda: IPair(1, ()),
                        lambda: ProbeRecord(1), lambda: MutableString("key"),
                        lambda: make_ephemeron(False, False))
        for make in constructors:
            with self.subTest(constructor=make):
                key = make()
                datum = Pair(key, ())
                key_ref, datum_ref = ref(key), ref(datum)
                e = make_ephemeron(key, datum)
                self.assertIs(ephemeron_key(e), key)
                self.assertIs(ephemeron_datum(e), datum)
                del datum
                gc.collect()
                self.assertIsNotNone(datum_ref())
                self.assertFalse(ephemeron_broken_q(e))
                self.assertTrue(reference_barrier(key))
                del key
                gc.collect()
                self.assertIsNone(key_ref())
                self.assertIsNone(datum_ref())
                self.assertTrue(ephemeron_broken_q(e))
                self.assertIs(ephemeron_key(e), False)
                self.assertIs(ephemeron_datum(e), False)

    def test_live_datum_keeps_key_alive(self):
        key = Pair("key", ())
        datum = Pair(key, ())
        e = make_ephemeron(key, datum)
        del key
        gc.collect()
        self.assertIs(ephemeron_key(e), datum.car)
        self.assertFalse(ephemeron_broken_q(e))
        del datum
        gc.collect()
        self.assertTrue(ephemeron_broken_q(e))

    def test_same_key_and_datum(self):
        key = Pair("key", ())
        e = make_ephemeron(key, key)
        gc.collect()
        self.assertIs(ephemeron_key(e), key)
        self.assertIs(ephemeron_datum(e), key)
        del key
        gc.collect()
        self.assertTrue(ephemeron_broken_q(e))

    def test_dead_ephemeron_detaches_from_live_key(self):
        key = Pair(1, ())
        d1, d2 = Pair(2, ()), Pair(3, ())
        r1, r2 = ref(d1), ref(d2)
        e1, e2 = make_ephemeron(key, d1), make_ephemeron(key, d2)
        del d1, d2, e1
        gc.collect()
        self.assertIsNone(r1())
        self.assertIs(ephemeron_datum(e2), r2())
        del e2
        gc.collect()
        self.assertIsNone(r2())
        self.assertEqual(key.car, 1)

    def test_cross_ephemeron_cycle(self):
        a, b = Pair("a", ()), Pair("b", ())
        ea, eb = make_ephemeron(a, b), make_ephemeron(b, a)
        del b
        gc.collect()
        self.assertFalse(ephemeron_broken_q(ea))
        self.assertFalse(ephemeron_broken_q(eb))
        self.assertIs(ephemeron_datum(eb), a)
        del a
        gc.collect()
        self.assertTrue(ephemeron_broken_q(ea))
        self.assertTrue(ephemeron_broken_q(eb))

    def test_false_fields_and_conservative_keys(self):
        e = make_ephemeron(False, False)
        self.assertTrue(ephemeron_q(e))
        self.assertFalse(ephemeron_broken_q(e))
        self.assertIs(ephemeron_key(e), False)
        self.assertIs(ephemeron_datum(e), False)
        self.assertTrue(reference_barrier(False))
        for key in ([], bytearray(b"x"), object(), 1, "x"):
            e = make_ephemeron(key, key)
            gc.collect()
            self.assertFalse(ephemeron_broken_q(e))
            self.assertIs(ephemeron_key(e), key)
            self.assertIs(ephemeron_datum(e), key)
        root = make_rlist(1000, 1)
        key, equivalent = rlist_tail(root, 42), rlist_tail(root, 42)
        e = make_ephemeron(key, "datum")
        del root, key
        gc.collect()
        self.assertFalse(ephemeron_broken_q(e))
        self.assertTrue(eq_q(ephemeron_key(e), equivalent))

    def test_concurrent_shared_key_associations(self):
        key = Pair(1, ())

        def create(i):
            datum = Pair(i, key)
            e = make_ephemeron(key, datum)
            self.assertIs(ephemeron_key(e), key)
            self.assertIs(ephemeron_datum(e), datum)
            return e, ref(datum)

        with ThreadPoolExecutor(max_workers=8) as pool:
            entries = list(pool.map(create, range(128)))
        for i, (e, datum_ref) in enumerate(entries):
            self.assertEqual(ephemeron_datum(e).car, i)
            self.assertIs(ephemeron_datum(e), datum_ref())
        del e
        refs = [datum_ref for _, datum_ref in entries]
        del entries
        gc.collect()
        self.assertTrue(all(datum_ref() is None for datum_ref in refs))

    def test_invalid_access(self):
        self.assertFalse(ephemeron_q(Pair(1, 2)))
        for proc in (ephemeron_broken_q, ephemeron_key, ephemeron_datum):
            with self.assertRaises(TypeError):
                proc(False)
