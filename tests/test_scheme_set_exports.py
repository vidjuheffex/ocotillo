"""Exact final SRFI 113 exports and canonical Red Edition re-exports."""

import unittest
from ocotillo import libraries

EXPORTS = set("""
set set-unfold set? set-contains? set-empty? set-disjoint? set-member 
set-element-comparator set-adjoin set-adjoin! set-replace set-replace! set-delete 
set-delete! set-delete-all set-delete-all! set-search! set-size set-find set-count 
set-any? set-every? set-map set-for-each set-fold set-filter set-remove set-partition 
set-filter! set-remove! set-partition! set-copy set->list list->set! set=? set<? 
set>? set<=? set>=? set-union set-intersection set-difference set-xor set-union! 
set-intersection! set-difference! set-xor! set-comparator list->set bag bag-unfold 
bag? bag-contains? bag-empty? bag-disjoint? bag-member bag-element-comparator 
bag-adjoin bag-adjoin! bag-replace bag-replace! bag-delete bag-delete! bag-delete-all 
bag-delete-all! bag-search! bag-size bag-find bag-count bag-any? bag-every? bag-map 
bag-for-each bag-fold bag-filter bag-remove bag-partition bag-filter! bag-remove! 
bag-partition! bag-copy bag->list list->bag! bag=? bag<? bag>? bag<=? bag>=? 
bag-union bag-intersection bag-difference bag-xor bag-union! bag-intersection! 
bag-difference! bag-xor! bag-comparator list->bag bag-sum bag-sum! bag-product 
bag-product! bag-unique-size bag-element-count bag-for-each-unique bag-fold-unique 
bag-increment! bag-decrement! bag->set set->bag set->bag! bag->alist alist->bag
""".split())


class SchemeSetExports(unittest.TestCase):
    def test_exact_exports_and_canonical_bindings(self):
        original = libraries.load(("srfi", 113)).__scheme_exports__
        facade = libraries.load(("scheme", "set")).__scheme_exports__
        self.assertEqual(len(EXPORTS), 113)
        self.assertEqual(set(original), EXPORTS)
        self.assertEqual(set(facade), EXPORTS)
        for name in EXPORTS:
            with self.subTest(name=name):
                self.assertIs(facade[name], original[name])


if __name__ == "__main__":
    unittest.main()
