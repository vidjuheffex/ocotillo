"""Storage invariants and persistence independently of Scheme callbacks."""
import random
import unittest

from ocotillo.runtime import persistent_mappings as p


def compare(a, b):
    return (a > b) - (a < b)


def equal(a, b):
    return a == b


class PersistentMappingStorageTests(unittest.TestCase):
    def assert_avl(self, tree):
        if tree is None:
            return 0, 0
        lh, ls = self.assert_avl(tree.left)
        rh, rs = self.assert_avl(tree.right)
        self.assertLessEqual(abs(lh - rh), 1)
        self.assertEqual(tree.height, max(lh, rh) + 1)
        self.assertEqual(tree.size, ls + rs + 1)
        if tree.left:
            self.assertLess(p.avl_extreme(tree.left, True)[0], tree.key)
        if tree.right:
            self.assertGreater(p.avl_extreme(tree.right)[0], tree.key)
        return tree.height, tree.size

    def test_avl_persistent_random_updates(self):
        rng = random.Random(146)
        tree = None
        expected = {}
        histories = []
        for i in range(1500):
            key = rng.randrange(400)
            if i % 50 == 0:
                histories.append((tree, dict(expected)))
            if rng.randrange(3) == 0:
                tree = p.avl_delete(tree, key, compare)
                expected.pop(key, None)
            else:
                tree = p.avl_put(tree, key, i, compare)
                expected[key] = i
            self.assertEqual(list(p.avl_entries(tree)), sorted(expected.items()))
            self.assert_avl(tree)
        for old, data in histories:
            self.assertEqual(list(p.avl_entries(old)), sorted(data.items()))
            self.assert_avl(old)

    def test_avl_splits_joins_and_neighbors(self):
        data = [(k * 2, k) for k in range(512)]
        tree = p.avl_from_sorted(data)
        for key in range(-1, 1026):
            a, mid, b = p.avl_split(tree, key, compare)
            lo = [(k, v) for k, v in data if k < key]
            hi = [(k, v) for k, v in data if k > key]
            self.assertEqual(list(p.avl_entries(a)), lo)
            self.assertEqual(list(p.avl_entries(b)), hi)
            self.assertEqual(mid, (key, key // 2) if key % 2 == 0 and 0 <= key < 1024 else None)
            self.assert_avl(a)
            self.assert_avl(b)
            self.assertEqual(p.avl_neighbor(tree, key, compare), lo[-1] if lo else None)
            self.assertEqual(p.avl_neighbor(tree, key, compare, True), hi[0] if hi else None)
            if mid is not None:
                joined = p.avl_join(a, *mid, b)
                self.assertEqual(list(p.avl_entries(joined)), data)
                self.assert_avl(joined)
        self.assertEqual(list(p.avl_entries(tree, True)), list(reversed(data)))

    def test_avl_shares_untouched_branches(self):
        tree = p.avl_from_sorted([(i, i) for i in range(255)])
        edited = p.avl_put(tree, 1, "changed", compare)
        self.assertIs(edited.right, tree.right)
        self.assertEqual(p.avl_lookup(tree, 1, compare), (1, 1))
        self.assertEqual(p.avl_lookup(edited, 1, compare), (1, "changed"))
        self.assertIs(p.avl_put(tree, 1, 99, compare, True), tree)
        self.assertIs(p.avl_delete(tree, 999, compare), tree)

    def test_hamt_persistent_updates_and_collisions(self):
        rng = random.Random(146)
        tree = None
        expected = {}
        histories = []

        def code(key):
            # Include large hash fragments and deliberate collisions.
            return p.hash_code((key % 41) * 0x9e3779b97f4a7c15)

        for i in range(1800):
            k = rng.randrange(400)
            if i % 50 == 0:
                histories.append((tree, dict(expected)))
            if rng.randrange(3) == 0:
                tree = p.hamt_delete(tree, code(k), k, equal)
                expected.pop(k, None)
            else:
                tree = p.hamt_put(tree, code(k), k, i, equal)
                expected[k] = i
            self.assertEqual(p.size(tree), len(expected))
            self.assertEqual(dict(p.hamt_entries(tree)), expected)
            self.assertEqual(p.hamt_lookup(tree, code(k), k, equal),
                             (k, expected[k]) if k in expected else None)
        for old, data in histories:
            self.assertEqual(dict(p.hamt_entries(old)), data)
            self.assertEqual(p.size(old), len(data))

    def test_hamt_shares_untouched_branches(self):
        tree = None
        for k in range(32):
            tree = p.hamt_put(tree, k, k, k, equal)
        updated = p.hamt_put(tree, 1, 1, "new", equal)
        self.assertIs(updated.children[0], tree.children[0])
        self.assertIs(updated.children[31], tree.children[31])
        self.assertEqual(p.hamt_lookup(tree, 1, 1, equal), (1, 1))
        self.assertIs(p.hamt_put(tree, 1, 1, "ignored", equal, True), tree)
        self.assertIs(p.hamt_delete(tree, 100, 100, equal), tree)

    def test_hamt_high_bit_and_compression(self):
        a, b = 0, 1 << 63
        tree = p.hamt_put(None, a, "a", 1, equal)
        tree = p.hamt_put(tree, b, "b", 2, equal)
        tree = p.hamt_put(tree, a, "c", 3, equal)
        self.assertEqual(p.size(tree), 3)
        self.assertEqual(p.hamt_lookup(tree, b, "b", equal), ("b", 2))
        compressed = p.hamt_delete(tree, b, "b", equal)
        self.assertIsInstance(compressed, p.Leaf)
        self.assertEqual(dict(p.hamt_entries(compressed)), {"a": 1, "c": 3})
        self.assertEqual(p.hamt_lookup(compressed, a, "c", equal), ("c", 3))
        self.assertIsNone(p.hamt_lookup(compressed, b, "b", equal))
        restored = p.hamt_put(compressed, b, "b", 4, equal)
        self.assertEqual(dict(p.hamt_entries(restored)), {"a": 1, "b": 4, "c": 3})
        self.assertEqual(p.hamt_lookup(restored, b, "b", equal), ("b", 4))
        self.assertEqual(p.hamt_lookup(tree, b, "b", equal), ("b", 2))
        self.assertEqual(p.size(tree), 3)
        # With a sibling at the root, only the collapsed hash-prefix
        # subtree may be replaced; the sibling remains shared.
        with_sibling = p.hamt_put(tree, 1, "d", 5, equal)
        sibling = with_sibling.children[1]
        edited = p.hamt_delete(with_sibling, b, "b", equal)
        self.assertIsInstance(edited.children[0], p.Leaf)
        self.assertIs(edited.children[1], sibling)
        self.assertEqual(dict(p.hamt_entries(edited)), {"a": 1, "c": 3, "d": 5})
        self.assertEqual(p.hamt_lookup(edited, 1, "d", equal), ("d", 5))
        with self.assertRaises(ValueError):
            p.hash_code(-1)
        with self.assertRaises(ValueError):
            p.hash_code(True)
