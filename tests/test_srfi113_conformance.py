"""Run the pinned upstream SRFI 113 tests and independent contracts."""

from hashlib import sha1
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent / "srfi113"
UPSTREAM_BLOB = "1b2c5ca827177775853b029bf0b639a51448d8cf"
UPSTREAM_ASSERTIONS = 282


def adapted_upstream(source):
    """Adapt the pinned Chicken test harness, not the tested expressions.

    Chicken supports interleaved internal definitions/expressions. Run the
    groups sequentially at top level using SRFI 64 begin/end. The four
    comparison scopes are explicit assignments and restorations.
    """
    lines = source.splitlines()
    groups = []
    scopes = {159: (195, "set=?"), 226: (235, "set=?"),
              444: (490, "bag=?"), 520: (529, "bag=?")}
    for start, (end, comparator) in scopes.items():
        assert lines[start - 1].strip() == f"(parameterize ((current-test-comparator {comparator}))"
        lines[start - 1] = f"(set! current-test-comparator {comparator})"
        assert lines[end - 1].endswith("))")
        lines[end - 1] = lines[end - 1][:-1] + "\n(set! current-test-comparator equal?)"
    result = []
    for i, line in enumerate(lines, 1):
        if i in (5, 6, 7, 8):
            assert line.startswith(("(use ", "(load "))
            continue
        start = re.fullmatch(r'\(test-group ("[^"]+")', line)
        if start:
            groups.append(start.group(1))
            result.append(f"(test-begin {groups[-1]})")
        elif re.match(r"^\)\s*; end ", line):
            result.append(f"(test-end {groups.pop()})")
        else:
            result.append(line)
    assert not groups
    return "\n".join(result) + "\n"


class SRFI113Conformance(unittest.TestCase):
    def run_scheme(self, source):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "suite.scm"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(path)],
                cwd=directory, text=True, capture_output=True, timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_upstream(self):
        data = (HERE / "sets-test.scm").read_bytes()
        self.assertEqual(sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
                         UPSTREAM_BLOB)
        source = (HERE / "adapter.scm").read_text(encoding="utf-8")
        output = self.run_scheme(source + "\n" + adapted_upstream(data.decode("utf-8")))
        summary = re.search(
            r"%%%% Summary: (\d+) passed, 0 failed, 0 skipped, "
            r"0 expected failed, 0 unexpected passed", output)
        self.assertIsNotNone(summary, output)
        self.assertEqual(int(summary[1]), UPSTREAM_ASSERTIONS, output)

    def test_contracts(self):
        output = self.run_scheme((HERE / "contracts.scm").read_text(encoding="utf-8"))
        self.assertIn("SRFI113-CONTRACTS OK", output)

    def test_portable(self):
        output = self.run_scheme((HERE / "portable.scm").read_text(encoding="utf-8"))
        self.assertIn("SRFI113-PORTABLE OK", output)


if __name__ == "__main__":
    unittest.main()
