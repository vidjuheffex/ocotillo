"""Conformance tests against the pinned SRFI 125 suite and new contracts."""

from __future__ import annotations

from hashlib import sha1
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent / "srfi125"
UPSTREAM_BLOB = "d8809ed7c94a75fe9bca79fbe1f46b733180dd61"

# The final specification makes different equality predicates an error.
# The upstream suite's historical cases below compare incompatible tables.
# Remove only those assertions; the portable contracts verify rejection.
OMIT = {
    (234, 240): "pairwise comparison includes symbol=? versus eq?",
    (632, 634): "union of eqv? and = tables",
    (636, 638): "intersection of eqv? and = tables",
}


class SRFI125Conformance(unittest.TestCase):
    def run_scheme(self, source):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(path)], cwd=directory,
                text=True, capture_output=True, timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_pinned_upstream_suite(self):
        data = (HERE / "tables-test.sps").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
                         UPSTREAM_BLOB)
        lines = data.decode("utf-8").splitlines(keepends=True)
        for (start, end), reason in OMIT.items():
            lines[start - 1:end] = [f"; adapter: {reason}\n"] * (end - start + 1)
        source = "".join(lines)
        # SRFI 126 is not implemented. This operation has the same
        # contract as SRFI 125's hash-table-copy with an explicit #t.
        self.assertEqual(source.count("        (only (srfi 126) hashtable-copy)\n"), 1)
        source = source.replace("        (only (srfi 126) hashtable-copy)\n", "")
        self.assertEqual(source.count("(hashtable-copy "), 1)
        source = source.replace("(hashtable-copy ", "(hash-table-copy ")
        output = self.run_scheme(source)
        self.assertIn("Done.", output)
        self.assertNotIn("Error: test failed", output)

    def test_contracts(self):
        output = self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))
        self.assertIn("SRFI125-CONTRACTS OK", output)
        self.assertRegex(output, r"[1-9][0-9]* passed, 0 failed, 0 skipped, "
                                 r"0 expected failed, 0 unexpected passed")

    def test_portable(self):
        output = self.run_scheme((HERE / "portable.scm").read_text(encoding="utf-8"))
        self.assertIn("SRFI125-PORTABLE OK", output)

    def test_native_numeric_hash_probe(self):
        output = self.run_scheme(
            (HERE / "numeric-hash-probe.scm").read_text(encoding="utf-8")
        )
        self.assertIn("SRFI128-NUMERIC-HASH OK", output)
        self.assertNotIn("DIVERGENCE", output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
