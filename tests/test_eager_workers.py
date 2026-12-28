"""Desktop eager futures share idle workers while retaining independent jobs."""

import gc
import threading
import time
import unittest
import weakref
from contextvars import ContextVar
from unittest.mock import patch

from ocotillo.lang.module import Compiler
from ocotillo.runtime import eager_workers as workers
from ocotillo.runtime import srfi18_runtime as threads


class EagerWorkers(unittest.TestCase):
    def setUp(self):
        self.cache = workers._Cache(limit=1, timeout=2)
        self.enterContext(patch.object(workers, "_cache", self.cache))
        compiler = Compiler()
        compiler.run("""
          (import (scheme base) (srfi 290))
          (define (start thunk) (async (thunk)))
          (define (eager thunk) (make-eager-future thunk))
          (define (lazy thunk) (make-lazy-future thunk))
        """)
        self.env = compiler.env

    def wait_idle(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with self.cache.lock:
                if self.cache.idle:
                    return
            time.sleep(0.001)
        self.fail("worker did not become idle")

    def test_retirement_after_worker_local_reuse(self):
        closed = []
        get = workers.worker_local.make_worker_local(object, closed.append)
        results = []
        for _ in range(2):
            job = self.env["start"](get)
            results.append(self.env["touch"](job, 5))
            self.wait_idle()
        self.cache.retire_idle()
        self.assertIs(results[0], results[1])
        self.assertEqual(closed, [results[0]])

    def test_eager_constructors_share_idle_threads(self):
        marker = ContextVar("marker", default=None)

        def probe():
            seen = marker.get()
            marker.set("changed")
            return threading.current_thread(), threads.current_thread(), seen

        results = []
        for constructor in ("start", "spawn", "eager"):
            future = self.env[constructor](probe)
            results.append(self.env["touch"](future, 5))
            self.wait_idle()
        self.assertEqual(len({native for native, _, _ in results}), 1)
        self.assertEqual(len({logical for _, logical, _ in results}), 3)
        self.assertTrue(all(value is None for _, _, value in results))

    def test_busy_parents_do_not_block_nested_work(self):
        barrier = threading.Barrier(5, timeout=5)

        def parent():
            barrier.wait()
            child = self.env["start"](lambda: 42)
            return self.env["touch"](child, 5)

        jobs = [self.env["start"](parent) for _ in range(4)]
        barrier.wait()
        self.assertEqual([self.env["touch"](job, 10) for job in jobs], [42] * 4)

    def test_surplus_threads_exit_and_retained_thread_expires(self):
        self.cache.timeout = 0.5
        barrier = threading.Barrier(5, timeout=5)

        def probe():
            barrier.wait()
            return threading.current_thread()

        jobs = [self.env["spawn"](probe) for _ in range(4)]
        barrier.wait()
        native = {self.env["touch"](job, 5) for job in jobs}
        self.assertEqual(len(native), 4)
        self.wait_idle()
        with self.cache.lock:
            self.assertEqual(len(self.cache.idle), 1)
        for thread in native:
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertFalse(self.cache.idle)

    def test_lazy_and_explicit_threads_stay_dedicated(self):
        eager = self.env["spawn"](threading.current_thread)
        native = self.env["touch"](eager, 5)
        self.wait_idle()
        lazy = self.env["lazy"](threading.current_thread)
        self.assertIsNot(self.env["touch"](lazy, 5), native)
        thread = threads.make_thread(threading.current_thread)
        threads.thread_start_bang(thread)
        self.assertIsNot(threads.thread_join_bang(thread, 5), native)

    def test_idle_worker_releases_payload(self):
        class Payload:
            pass

        result = self.env["touch"](self.env["start"](Payload), 5)
        ref = weakref.ref(result)
        del result
        self.wait_idle()
        gc.collect()
        self.assertIsNone(ref())

    def test_failed_start_never_runs_thunk_or_poisons_next_job(self):
        seen = []
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("failed")):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                self.env["spawn"](lambda: seen.append(1))
        self.assertEqual(self.env["touch"](self.env["eager"](lambda: 42), 5), 42)
        self.assertEqual(seen, [])

    def test_warm_worker_does_not_require_a_new_thread(self):
        first = self.env["touch"](self.env["start"](threading.current_thread), 5)
        self.wait_idle()
        with patch.object(threading.Thread, "start", side_effect=AssertionError):
            second = self.env["touch"](self.env["start"](threading.current_thread), 5)
        self.assertIs(second, first)
