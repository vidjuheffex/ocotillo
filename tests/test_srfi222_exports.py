"""Check the public SRFI 222 interface."""

import unittest

from ocotillo import libraries


class CompoundExportsTests(unittest.TestCase):
    def test_export_inventory(self):
        exports = libraries.load(("srfi", 222)).__scheme_exports__
        self.assertEqual(set(exports), {
            "make-compound", "compound?", "compound-subobjects", "compound-length",
            "compound-ref", "compound-map", "compound-map->list", "compound-filter",
            "compound-predicate", "compound-access",
        })
