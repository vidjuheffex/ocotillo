"""Check the procedures and syntax exported by the native XML libraries."""

import unittest
from pathlib import Path

from ocotillo import libraries, names


class XmlExportsTests(unittest.TestCase):
    def test_upstream_exports(self):
        """Compare with the WAK declarations pinned in docs/conformance/wak-sxml-port.md."""
        inventory = Path(__file__).with_name("wak") / "exports.txt"
        for block in inventory.read_text(encoding="utf-8").strip().split("\n\n"):
            library, exports = block.split("\n", 1)
            with self.subTest(library=library):
                module = libraries.load(tuple(map(names.munge, library.split())))
                actual = set(module.__scheme_exports__) | set(module.__scheme_macros__)
                self.assertEqual(actual, set(exports.split()))

    def test_shared_sxpath_bindings(self):
        """Keep the historical selector's common combinators import-compatible."""
        legacy = libraries.load(("ssax", "sxpath")).__scheme_exports__
        shared = libraries.load(("sxml", "sxpathlib")).__scheme_exports__
        for name in (
            "nodeset?", "node-eq?", "node-equal?", "node-pos", "node-filter",
            "take-until", "take-after", "map-union", "node-reverse", "select-kids",
            "node-self", "node-join", "node-reduce", "node-or",
        ):
            with self.subTest(name=name):
                original = "sxml:filter" if name == "node-filter" else name
                self.assertIs(legacy[name], shared[original])
