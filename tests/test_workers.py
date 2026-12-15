"""Exercise the public Scheme API with the desktop worker backend."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class WorkerTests(unittest.TestCase):
    def test_scheme_workers(self):
        script = Path(__file__).resolve().parent / "workers" / "run.scm"
        with tempfile.TemporaryDirectory() as directory:
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", str(script)],
                cwd=directory, capture_output=True, text=True, timeout=60,
            )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
