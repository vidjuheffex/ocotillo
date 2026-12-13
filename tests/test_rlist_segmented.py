"""Sequence-oracle, invariant and work-count tests for the segmented kernel."""
import itertools
import random
import unittest
from collections import Counter
from contextlib import contextmanager
import sys

from ocotillo.runtime import rlist_segmented as seq


@contextmanager
def work():
    # Count algorithmic function entries in the kernel, not wall-clock time.
    # Generator resumes count as entries, so rank scans are included.
    counts = Counter()
    previous = sys.getprofile()
    source = seq.__file__

    def record(frame, event, arg):
        if event == "call" and frame.f_code.co_filename == source:
            counts[frame.f_code.co_name] += 1

    sys.setprofile(record)
    try:
        yield counts
    finally:
        sys.setprofile(previous)


def shaped(widths, arity=3):
    tree = seq.Leaf(7)
    digits = []
    for width in widths:
        digits.append((tree,) * width)
        tree = seq._link(*((tree,) * arity))
    forest = None
    for digit in reversed(digits):
        forest = seq._put(digit, forest)
    seq.check_invariants(forest)
    return forest


class SegmentedTests(unittest.TestCase):
    def assert_sequence(self, forest, expected):
        self.assertTrue(seq.check_invariants(forest))
        self.assertEqual(seq.size(forest), len(expected))
        self.assertEqual(tuple(seq.values(forest)), expected)

    def test_small_operations(self):
        for n in range(128):
            items = tuple(range(n))
            forest = seq.from_items(items)
            self.assert_sequence(forest, items)
            for i in range(n + 1):
                self.assert_sequence(seq.drop(forest, i), items[i:])
                if i < n:
                    self.assertEqual(seq.ref(forest, i), i)
                    self.assert_sequence(seq.replace(forest, i, -1), items[:i] + (-1,) + items[i + 1:])
            for i in range(n):
                value, forest = seq.pop_front(forest)
                self.assertEqual(value, i)
                self.assertTrue(seq.check_invariants(forest))
            self.assertIsNone(forest)

    def test_all_small_concatenations(self):
        lefts = [seq.from_items(range(n)) for n in range(128)]
        rights = [seq.from_items(range(1000, 1000 + n)) for n in range(128)]
        for n, left in enumerate(lefts):
            for m, right in enumerate(rights):
                self.assert_sequence(seq.concat(left, right), tuple(range(n)) + tuple(range(1000, 1000 + m)))

    def test_repeated_allocation_and_ends(self):
        for n in range(1, 10_000):
            forest = seq.repeat(n, 42)
            self.assertTrue(seq.check_invariants(forest))
            extended = seq.prepend(1, forest)
            value, shortened = seq.pop_front(forest)
            self.assertEqual(value, 42)
            self.assertEqual(seq.size(extended), n + 1)
            self.assertEqual(seq.size(shortened), n - 1)
            self.assertTrue(seq.check_invariants(extended))
            self.assertTrue(seq.check_invariants(shortened))

    def test_arbitrary_regular_digits(self):
        for depth in range(1, 7):
            for widths in itertools.product(range(1, 5), repeat=depth):
                extremes = [min(3, d) for d in widths[:-1] if d != 2]
                if any(a == b for a, b in zip(extremes, extremes[1:])):
                    continue
                for arity in (2, 3):
                    forest = shaped(widths, arity)
                    n = seq.size(forest)
                    self.assertTrue(seq.check_invariants(seq.prepend(1, forest)))
                    self.assertTrue(seq.check_invariants(seq.pop_front(forest)[1]))
                    for i in {0, 1, n // 2, n - 1, n}:
                        rest = seq.drop(forest, i)
                        self.assertTrue(seq.check_invariants(rest))
                        self.assertEqual(seq.size(rest), n - i)
                        if rest is not None:
                            self.assertEqual(seq.front(rest), 7)

    def test_persistent_histories(self):
        rng = random.Random(101)
        versions = [(seq.repeat(100, "x"), ("x",) * 100), (None, ())]
        for serial in range(20_000):
            forest, items = rng.choice(versions)
            op = rng.randrange(5)
            if op == 0 or not items:
                result, expected = seq.prepend(serial, forest), (serial, *items)
            elif op == 1:
                first, result = seq.pop_front(forest)
                self.assertEqual(first, items[0])
                expected = items[1:]
            elif op == 2:
                i = rng.randrange(len(items))
                result, expected = seq.replace(forest, i, serial), items[:i] + (serial,) + items[i + 1:]
            elif op == 3:
                right, suffix = rng.choice(versions)
                if len(items) + len(suffix) > 512:
                    continue
                result, expected = seq.concat(forest, right), items + suffix
            else:
                i = rng.randrange(len(items) + 1)
                result, expected = seq.drop(forest, i), items[i:]
            self.assert_sequence(result, expected)
            self.assert_sequence(forest, items)
            versions.append((result, expected))

    def test_adversarial_constant_end_work(self):
        for depth in (2, 8, 20, 64, 128):
            # The first conflicting extreme is at an arbitrary rank.
            for widths in ([2] * depth + [3, 2],
                           [2] * depth + [1, 4, 1, 2],
                           [4, 2] + [2] * depth + [1, 3],
                           [1, 4] + [2] * depth + [1, 2]):
                forest = shaped(widths)
                for operation in (lambda: seq.prepend(-1, forest), lambda: seq.pop_front(forest)[1]):
                    with work() as counts:
                        result = operation()
                    self.assertLessEqual(sum(counts.values()), 160, counts)
                    self.assertTrue(seq.check_invariants(result))

    def test_compressed_join_and_index_sensitive_drop(self):
        for n in (10**3, 10**6, 10**12, 2**128):
            left, right = seq.repeat(n, "a"), seq.repeat(n, "b")
            with work() as counts:
                joined = seq.concat(left, right)
            self.assertLessEqual(sum(counts.values()), 160 * (n.bit_length() + 1), counts)
            self.assertTrue(seq.check_invariants(joined))
            self.assertEqual(seq.size(joined), 2 * n)
            self.assertEqual(seq.ref(joined, n - 1), "a")
            self.assertEqual(seq.ref(joined, n), "b")
            self.assertEqual(seq.ref(joined, 2 * n - 1), "b")
            for k in (1, 2, 4, 16, 100, n - 1, n):
                with work() as counts:
                    rest = seq.drop(joined, k)
                self.assertLessEqual(sum(counts.values()), 200 * (k.bit_length() + 1), counts)
                self.assertTrue(seq.check_invariants(rest))
                self.assertEqual(seq.size(rest), 2 * n - k)
                self.assertEqual(seq.front(rest), "a" if k < n else "b")
            changed = seq.replace(joined, n, "c")
            self.assertEqual(seq.ref(changed, n), "c")
            self.assertEqual(seq.ref(joined, n), "b")


if __name__ == "__main__":
    unittest.main()
