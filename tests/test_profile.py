"""Isolation of desktop profiling sessions."""

import io
import threading
import tracemalloc
from contextvars import copy_context
import unittest
from contextlib import redirect_stderr

from ocotillo import libraries
from ocotillo.runtime.profile import profile


class ProfileTests(unittest.TestCase):
    def test_exception_restores_observer_and_allows_new_profile(self):
        previous = libraries.profile_code.get()
        output = io.StringIO()
        with redirect_stderr(output):
            with self.assertRaisesRegex(ValueError, "stop"):
                with profile(), profile():
                    raise ValueError("stop")
            self.assertIs(libraries.profile_code.get(), previous)
            with profile():
                pass
        self.assertEqual(output.getvalue().count("[Scheme]"), 2)

    def test_worker_with_inherited_context(self):
        def record():
            with profile():
                pass

        output = io.StringIO()
        with redirect_stderr(output), profile():
            worker = threading.Thread(target=copy_context().run, args=(record,), name="mesh")
            worker.start()
            worker.join()
        self.assertEqual(output.getvalue().count("[Scheme]"), 2)
        self.assertIn(f"(mesh {worker.ident})", output.getvalue())

    def test_respects_host_tracing(self):
        if not tracemalloc.is_tracing():
            tracemalloc.start()
            self.addCleanup(tracemalloc.stop)
        with redirect_stderr(io.StringIO()), profile(runtime=False, memory=True):
            allocation = bytearray(4096)
        self.assertTrue(tracemalloc.is_tracing())
        self.assertEqual(len(allocation), 4096)
