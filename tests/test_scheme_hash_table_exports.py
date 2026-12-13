"""Check the complete SRFI 125 and canonical R7RS-large facade exports."""

import unittest

from ocotillo import libraries

EXPORTS = set("""
make-hash-table hash-table hash-table-unfold alist->hash-table
hash-table? hash-table-contains? hash-table-empty? hash-table=?
hash-table-mutable? hash-table-ref hash-table-ref/default
hash-table-set! hash-table-delete! hash-table-intern! hash-table-update!
hash-table-update!/default hash-table-pop! hash-table-clear!
hash-table-size hash-table-keys hash-table-values hash-table-entries
hash-table-find hash-table-count
hash-table-map hash-table-for-each hash-table-map! hash-table-map->list
hash-table-fold hash-table-prune!
hash-table-copy hash-table-empty-copy hash-table->alist
hash-table-union! hash-table-intersection! hash-table-difference! hash-table-xor!
hash string-hash string-ci-hash hash-by-identity
hash-table-equivalence-function hash-table-hash-function
hash-table-exists? hash-table-walk hash-table-merge!
""".split())


class SchemeHashTableExports(unittest.TestCase):
    def test_exact_exports_and_canonical_bindings(self):
        srfi = libraries.load(("srfi", 125)).__scheme_exports__
        facade = libraries.load(("scheme", "hash-table")).__scheme_exports__
        self.assertEqual(len(EXPORTS), 46)
        self.assertEqual(set(srfi), EXPORTS)
        self.assertEqual(set(facade), EXPORTS)
        for name in EXPORTS:
            with self.subTest(name=name):
                self.assertIs(facade[name], srfi[name])
        self.assertIs(srfi["hash-table-exists?"], srfi["hash-table-contains?"])
        self.assertIs(srfi["hash-table-merge!"], srfi["hash-table-union!"])

    def test_srfi69_interface_stays_distinct(self):
        old = libraries.load(("srfi", 69)).__scheme_exports__
        new = libraries.load(("srfi", 125)).__scheme_exports__
        table = old["make-hash-table"]()
        old["hash-table-set!"](table, 1, "one")
        self.assertTrue(old["hash-table?"](table))
        self.assertFalse(new["hash-table?"](table))
        self.assertEqual(old["hash-table-ref"](table, 1), "one")
        self.assertIsNot(new["make-hash-table"], old["make-hash-table"])


if __name__ == "__main__":
    unittest.main()
