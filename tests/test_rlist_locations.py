"""Integrated SRFI 101 location, persistence, and complexity contracts."""
import random
import sys
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier

from ocotillo.runtime import random_access_lists as r, rlist_segmented as seq
from ocotillo.runtime.base_runtime import eq_q, eqv_q
from ocotillo.runtime.hash_tables import identity_hash, eqv_hash
from ocotillo.runtime.pairs import Pair


@contextmanager
def work():
    counts = Counter()
    previous = sys.getprofile()
    sources = {r.__file__, seq.__file__}

    def record(frame, event, arg):
        if event == "call" and frame.f_code.co_filename in sources:
            counts[frame.f_code.co_name] += 1

    sys.setprofile(record)
    try:
        yield counts
    finally:
        sys.setprofile(previous)


class LocationTests(unittest.TestCase):
    def assert_same_location(self, first, second):
        self.assertTrue(eq_q(first, second))
        self.assertTrue(eqv_q(first, second))
        self.assertEqual(identity_hash(first), identity_hash(second))
        self.assertEqual(eqv_hash(first), eqv_hash(second))

    def test_suffix_identity(self):
        for n in range(1, 128):
            for xs in (r.rlist(*range(n)), r.make_rlist(n, 0),
                       r.rlist_set(r.make_rlist(n, 0), n // 2, 1),
                       r.rappend(r.make_rlist(n, 0), r.rlist(1, 2)),
                       r.rcons(-1, r.make_rlist(n, 0))):
                k = r.rlength(xs)
                far = r.rlist_tail(xs, k // 2)
                current = xs
                for i in range(k):
                    self.assert_same_location(r.rlist_tail(xs, i), current)
                    if i == k // 2:
                        self.assert_same_location(far, current)
                    current = current.cdr
                self.assertEqual(current, ())

    def test_copy_and_share(self):
        for n in range(1, 48):
            xs = r.rlist(*range(n))
            tail = r.rlist(*range(n, 2 * n))
            result = r.rappend(xs, tail)
            self.assert_same_location(r.rlist_tail(result, n), tail)
            for i in range(n):
                self.assertFalse(eq_q(r.rlist_tail(result, i), r.rlist_tail(xs, i)))
                changed = r.rlist_set(result, i, -1)
                self.assert_same_location(r.rlist_tail(changed, i + 1),
                                          r.rlist_tail(result, i + 1))
                for j in range(i + 1):
                    self.assertFalse(eq_q(r.rlist_tail(changed, j), r.rlist_tail(result, j)))
                self.assertEqual(tuple(r._items(changed)),
                                 tuple(range(i)) + (-1,) + tuple(range(i + 1, 2 * n)))
                self.assertEqual(tuple(r._items(result)), tuple(range(2 * n)))

    def test_random_histories(self):
        rng = random.Random(22)
        versions = [(r.make_rlist(100, 0), (0,) * 100)]
        for i in range(10_000):
            old, vals = rng.choice(versions)
            op = rng.randrange(4)
            if op == 0 or not vals:
                new, expected = r.rcons(i, old), (i, *vals)
                self.assert_same_location(new.cdr, old)
            elif op == 1:
                other, other_vals = rng.choice(versions)
                if len(vals) + len(other_vals) > 512:
                    continue
                new, expected = r.rappend(old, other), vals + other_vals
                self.assert_same_location(r.rlist_tail(new, len(vals)), other)
            elif op == 2:
                k = rng.randrange(len(vals))
                new, expected = r.rlist_set(old, k, i), vals[:k] + (i,) + vals[k + 1:]
                self.assert_same_location(r.rlist_tail(new, k + 1), r.rlist_tail(old, k + 1))
            else:
                k = rng.randrange(len(vals) + 1)
                new, expected = r.rlist_tail(old, k), vals[k:]
                self.assert_same_location(new, r.rlist_tail(old, k))
            self.assertEqual(tuple(r._items(new)), expected)
            self.assertEqual(tuple(r._items(old)), vals)
            versions.append((new, expected))

    def test_huge_and_counts(self):
        for n in (10**3, 10**6, 10**12, 2**128):
            a, b = r.make_rlist(n, "a"), r.make_rlist(n, "b")
            with work() as counts:
                c = r.rappend(a, b)
            self.assertLess(sum(counts.values()), 320 * (n.bit_length() + 1))
            self.assertEqual(r.rlength(c), 2 * n)
            self.assert_same_location(r.rlist_tail(c, n), b)
            for k in (1, 2, 4, 16, 100, n - 1, n):
                with work() as counts:
                    t = r.rlist_tail(c, k)
                self.assertLess(sum(counts.values()), 400 * (k.bit_length() + 1))
                self.assertEqual(t.car, "a" if k < n else "b")
                self.assert_same_location(t, r.rlist_tail(c, k))
                self.assert_same_location(t.cdr, r.rlist_tail(c, k + 1))
                with work() as counts:
                    changed = r.rlist_set(c, k, "z")
                self.assertLess(sum(counts.values()), 400 * (k.bit_length() + 1))
                self.assertEqual(r.rlist_ref(changed, k), "z")
                self.assert_same_location(r.rlist_tail(changed, k + 1), r.rlist_tail(c, k + 1))
                self.assertEqual(r.rlist_ref(c, k), "a" if k < n else "b")

    def test_concurrent_views(self):
        root = r.make_rlist(10**12, 0)
        gate = Barrier(8)

        def get(i):
            gate.wait(timeout=10)
            return root.cdr if i % 2 else r.rlist_tail(root, 1)

        with ThreadPoolExecutor(max_workers=8) as pool:
            tails = list(pool.map(get, range(8)))
        for tail in tails:
            self.assert_same_location(tail, tails[0])

    def test_graphs(self):
        a, b, c = Pair("a", None), Pair("b", None), Pair("c", None)
        a.cdr, b.cdr, c.cdr = b, c, b
        xs = r.literal_to_rlist(a)
        self.assertEqual(xs.car, "a")
        self.assertEqual(xs.cdr.car, "b")
        self.assert_same_location(xs.cdr.cdr.cdr, xs.cdr)
        self.assertFalse(r.rlist_q(xs))
        self.assertTrue(r.rlength_le_q(xs, 10**12))
        self.assertEqual(r.rlist_ref(xs, 10**12), "c")
        self.assert_same_location(r.rlist_tail(xs, 10**12), xs.cdr.cdr)
        self.assert_same_location(r.rappend(r.rlist(1, 2), xs).cdr.cdr, xs)
        ys = r.rlist_set(xs, 8, "changed")
        self.assertEqual(r.rlist_ref(ys, 8), "changed")
        self.assertEqual(r.rlist_ref(xs, 8), "c")
        self.assert_same_location(r.rlist_tail(ys, 9), r.rlist_tail(xs, 9))

        p = Pair(None, ())
        p.car = p
        converted = r.literal_to_rlist(p)
        self.assertIs(converted.car, converted)
        vec = []
        p = Pair(vec, ())
        vec.append(p)
        q = r.literal_to_rlist(vec)
        self.assertIs(q[0].car, q)
        p = Pair(1, ())
        q = r.literal_to_rlist([p, p])
        self.assertIs(q[0], q[1])

    def test_improper(self):
        xs = r.rcons(1, r.rcons(2, "tail"))
        self.assertFalse(r.rlist_q(xs))
        self.assertTrue(r.rlength_le_q(xs, 2))
        self.assertFalse(r.rlength_le_q(xs, 3))
        self.assertEqual(r.rlist_tail(xs, 2), "tail")
        self.assertEqual(r.rlist_ref(xs, 1), 2)
        ys = r.rappend(r.rlist(1, 2), xs)
        self.assert_same_location(r.rlist_tail(ys, 2), xs)
        self.assertEqual(r.rlist_tail(ys, 4), "tail")
        for proc in (r.rlength, r.rreverse, r.rlist_to_list):
            with self.assertRaises(TypeError):
                proc(xs)
        with self.assertRaises(TypeError):
            r.rappend(xs, r.rlist(1))
        with self.assertRaises(IndexError):
            r.rlist_tail(xs, 3)
        self.assertEqual(r.rlist_tail("tail", 0), "tail")

    def test_tagged_adversarial_ends(self):
        for depth in (2, 8, 20, 64, 128):
            for widths in ([2] * depth + [3, 2],
                           [2] * depth + [1, 4, 1, 2],
                           [4, 2] + [2] * depth + [1, 3],
                           [1, 4] + [2] * depth + [1, 2]):
                node = seq.Leaf(7)
                digits = []
                for width in widths:
                    digits.append((node,) * width)
                    node = seq._link(node, node, node)
                forest = None
                for digit in reversed(digits):
                    forest = seq._put(digit, forest)
                root = r._pair(seq.retag(forest, r._Origin()), ())
                with work() as counts:
                    extended = r.rcons(1, root)
                self.assertLessEqual(sum(counts.values()), 240, counts)
                self.assert_same_location(extended.cdr, root)
                with work() as counts:
                    shortened = root.cdr
                self.assertLessEqual(sum(counts.values()), 240, counts)
                self.assert_same_location(shortened, r.rlist_tail(root, 1))
                self.assertEqual(r.rlength(shortened), r.rlength(root) - 1)


if __name__ == "__main__":
    unittest.main()
