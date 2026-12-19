"""Exercise non-tail recursion in the standalone benchmark workers."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        # Isolate the build cache and run lists before any other workload
        # can raise the worker's recursion limit.
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bench = Path(directory.name) / "benchmarks"
        (self.bench / "workloads").mkdir(parents=True)
        for name in ("run.py", "compare_compiler.py", "workloads/lists.py", "workloads/lists.scm"):
            shutil.copyfile(ROOT / "benchmarks" / name, self.bench / name)

    def run_worker(self, script, *args):
        result = subprocess.run(
            [sys.executable, self.bench / script, "--worker", *args],
            env={**os.environ, "PYTHONPATH": str(ROOT)},
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])
        return json.loads(result.stdout)

    def test_lists_workload(self):
        report = self.run_worker("run.py", "ocotillo", "lists", "--max-time", "0")
        self.assertTrue(report["samples"])

    def test_lists_compiler_comparison(self):
        report = self.run_worker("compare_compiler.py", ROOT, self.bench / "cache")
        self.assertIn("lists", report["workloads"])
