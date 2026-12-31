"""Hash/equality invariants independent of any application or table API."""

from fractions import Fraction
import subprocess
import sys
import unittest

from ocotillo.runtime import hashing
from ocotillo.runtime.base_runtime import equal_q
from ocotillo.runtime.exact_complex import ExactComplex
from ocotillo.runtime.hashing import equal_hash, initial_hash_salt, number_hash
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.srfi69_runtime import (
    hash_table_ref,
    hash_table_set_bang,
    make_hash_table,
)
from ocotillo.runtime.text import MutableString


class UnhashableValue:
    """Two equal values have different default object representations."""

    __hash__ = None

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return type(other) is type(self) and self.value == other.value


class HashingTests(unittest.TestCase):
    def test_integer_pair_folds(self):
        for tail in (-3, Pair(-3, ()), Pair(-3, 4), Pair(False, ())):
            key = Pair(2**100, tail)
            expected = hashing.structural_hash(
                key, hashing._equal_atom_hash, hashing.HASH_SALT, hashing.HASH_BOUND,
                native_only=True,
            )
            for bound in (7, 65537, sys.maxsize):
                self.assertEqual(equal_hash(key, bound), expected % bound)

    def test_numeric_equivalence(self):
        groups = (
            (0, 0.0, -0.0, Fraction(0), 0j, ExactComplex(0, 0)),
            (7, 7.0, Fraction(7), 7 + 0j, ExactComplex(7, 0)),
            (Fraction(3, 8), 0.375, 0.375 + 0j, ExactComplex(Fraction(3, 8), 0)),
            (ExactComplex(Fraction(3, 8), Fraction(1, 2)), 0.375 + 0.5j),
            (float("inf"), complex(float("inf"), 0)),
            (2**2048, Fraction(2**2048)),
        )
        for group in groups:
            with self.subTest(group=group):
                self.assertEqual(len({number_hash(value, 17) for value in group}), 1)
                self.assertGreaterEqual(number_hash(group[0], 17), 0)
        for value in (float("nan"), complex(float("nan"), 1)):
            self.assertEqual(number_hash(value, 17), number_hash(value, 17))
        with self.assertRaises(TypeError):
            number_hash(True, 17)

    def test_fraction_distribution(self):
        values = [Fraction(n, 1024) for n in range(256)]
        for salt in (0, 17, 123456789):
            hashes = {number_hash(value, salt) for value in values}
            # Both complete hashes and the low dictionary-bucket bits matter.
            self.assertGreaterEqual(len(hashes), 250)
            self.assertGreaterEqual(len({h % 256 for h in hashes}), 120)

    def test_opaque_keys_use_identity_even_inside_vectors(self):
        a = UnhashableValue(42)
        b = UnhashableValue(42)
        self.assertNotEqual(repr(a), repr(b))
        different = (
            (a, b),
            ({"one": 1, 2: "two"}, {2: "two", "one": 1}),
            ([a, MutableString("same")], [b, "same"]),
        )
        for left, right in different:
            self.assertFalse(equal_q(left, right))
            table = make_hash_table()
            hash_table_set_bang(table, left, "left")
            hash_table_set_bang(table, right, "right")
            self.assertEqual(hash_table_ref(table, left), "left")
            self.assertEqual(hash_table_ref(table, right), "right")
        pairs = (
            (a, a),
            ([a, MutableString("same")], [a, "same"]),
            (bytearray([1, 2, 3]), bytearray([1, 2, 3])),
        )
        for left, right in pairs:
            self.assertTrue(equal_q(left, right))
            self.assertEqual(equal_hash(left), equal_hash(right))
            table = make_hash_table()
            hash_table_set_bang(table, left, "found")
            self.assertEqual(hash_table_ref(table, right), "found")

    def test_cycle_and_sharing_invariants(self):
        a = Pair("x", ())
        a.cdr = a
        b = Pair("x", Pair("x", ()))
        b.cdr.cdr = b
        self.assertTrue(equal_q(a, b))
        self.assertEqual(equal_hash(a), equal_hash(b))
        shared = Pair(1, ())
        self.assertEqual(
            equal_hash([shared, shared]),
            equal_hash([Pair(1, ()), Pair(1, ())]),
        )
        left = []
        right = []
        left.append(left)
        right.append(right)
        self.assertTrue(equal_q(left, right))
        self.assertEqual(equal_hash(left), equal_hash(right))

    def test_deep_keys(self):
        def key():
            value = ()
            for n in range(10000):
                value = Pair(n, value)
            return value

        left, right = key(), key()
        self.assertTrue(equal_q(left, right))
        self.assertEqual(equal_hash(left), equal_hash(right))
        table = make_hash_table()
        hash_table_set_bang(table, left, 1)
        self.assertEqual(hash_table_ref(table, right), 1)

    def test_process_salt(self):
        self.assertEqual(initial_hash_salt(), initial_hash_salt())
        self.assertGreaterEqual(initial_hash_salt(), 0)
        self.assertNotEqual(number_hash(Fraction(1, 2), 17), number_hash(Fraction(1, 2), 19))
        command = [
            sys.executable,
            "-c",
            "from ocotillo.runtime.hashing import initial_hash_salt; print(initial_hash_salt())",
        ]
        # Fresh processes must not reuse a compile-time or fixed hash salt.
        salts = {subprocess.check_output(command, text=True).strip() for _ in range(2)}
        self.assertEqual(len(salts), 2)


if __name__ == "__main__":
    unittest.main()
