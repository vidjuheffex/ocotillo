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
