"""Operation-count and persistent-history tests for the sequence candidate."""

import random
import unittest
from unittest.mock import patch

from ocotillo.runtime import rlist_finger_tree as ft


class FingerTreeTests(unittest.TestCase):
    def test_sizes_and_operations(self):
        for n in range(128):
            src = tuple(range(n))
            tree = ft.from_items(src)
            self.assertEqual(tree.size, n)
            self.assertEqual(tuple(ft.values(tree)), src)
            self.assertEqual(tuple(ft.values(ft.prepend(-1, tree))), (-1, *src))
            for i in range(n + 1):
                self.assertEqual(tuple(ft.values(ft.drop(tree, i))), src[i:])
                if i < n:
                    self.assertEqual(ft.ref(tree, i), i)
                    self.assertEqual(tuple(ft.values(ft.replace(tree, i, -1))),
                                     src[:i] + (-1,) + src[i + 1:])
            current = tree
            for value in src:
                item, current = ft.pop_front(current)
                self.assertEqual(item, value)
            self.assertIs(current, ft.EMPTY)

    def test_branched_history(self):
        rng = random.Random(101)
        versions = [(ft.EMPTY, ())]
        for _ in range(3000):
            tree, expected = rng.choice(versions)
            choice = rng.randrange(4)
            if choice == 0:
                value = rng.randrange(1000)
                next_tree, next_expected = ft.prepend(value, tree), (value, *expected)
            elif choice == 1:
                other, other_expected = rng.choice(versions)
                if len(expected) + len(other_expected) > 512:
                    continue
                next_tree, next_expected = ft.concat(tree, other), expected + other_expected
            elif choice == 2:
                i = rng.randrange(len(expected) + 1)
                next_tree, next_expected = ft.drop(tree, i), expected[i:]
            elif expected:
                i = rng.randrange(len(expected))
                next_tree = ft.replace(tree, i, -1)
                next_expected = expected[:i] + (-1,) + expected[i + 1:]
            else:
                continue
            self.assertEqual(next_tree.size, len(next_expected))
            self.assertEqual(tuple(ft.values(next_tree)), next_expected)
            self.assertEqual(tuple(ft.values(tree)), expected)
            versions.append((next_tree, next_expected))
        for tree, expected in versions:
            self.assertEqual(tuple(ft.values(tree)), expected)

    def test_large_compressed_join(self):
        for n in (1, 10**3, 10**6, 10**12):
            with patch.object(ft, "_deep", wraps=ft._deep) as deep, \
                    patch.object(ft, "_node", wraps=ft._node) as node:
                a, b = ft.repeat(n, "a"), ft.repeat(n, "b")
                c = ft.concat(a, b)
                self.assertLess(deep.call_count + node.call_count,
                                40 * (n.bit_length() + 1))
            self.assertEqual(c.size, 2 * n)
            self.assertEqual(ft.ref(c, n - 1), "a")
            self.assertEqual(ft.ref(c, n), "b")
            self.assertEqual(ft.ref(c, 2 * n - 1), "b")
            self.assertEqual(ft.ref(ft.drop(c, n), 0), "b")
            changed = ft.replace(c, n, "c")
            self.assertEqual(ft.ref(changed, n), "c")
            self.assertEqual(ft.ref(c, n), "b")

    def test_worst_case_end_cascade_is_real(self):
        # Valid trees with all full or all singleton prefixes are
        # counterexamples to the required worst-case constant bound.
        def shaped(depth, item, width):
            if depth == 0:
                return ft.Single(item)
            return ft._deep((item,) * width,
                            shaped(depth - 1, ft._node((item,) * 3), width),
                            (item,))

        for depth in (2, 8, 20):
            tree = shaped(depth, ft.Leaf("x"), 4)
            with patch.object(ft, "_prepend", wraps=ft._prepend) as prepend:
                extended = ft.prepend("new", tree)
            self.assertEqual(prepend.call_count, depth + 1)
            self.assertEqual(ft.ref(extended, 0), "new")
            self.assertEqual(ft.ref(tree, 0), "x")

            tree = shaped(depth, ft.Leaf("x"), 1)
            with patch.object(ft, "_pop_left", wraps=ft._pop_left) as pop:
                first, rest = ft.pop_front(tree)
            self.assertEqual(pop.call_count, depth + 1)
            self.assertEqual(first, "x")
            self.assertEqual(rest.size, tree.size - 1)


if __name__ == "__main__":
    unittest.main()
