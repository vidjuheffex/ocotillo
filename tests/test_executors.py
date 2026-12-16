"""Exercise failures on both sides of the admission boundary."""

import threading
import unittest
from unittest.mock import Mock, patch

from ocotillo.runtime import executors as rt
from ocotillo.runtime.srfi18_runtime import thread_join_bang


def identity(worker):
    return worker


class ExecutorTests(unittest.TestCase):
    def test_admission_failure_leaves_capacity(self):
        pool = rt.Executor(1, 0)
        rejected = Mock()
        with patch.object(rt, "thread_start_bang", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                rt.submit(pool, rejected, identity, 0)
        with self.assertRaises(MemoryError):
            rt.submit(pool, rejected, Mock(side_effect=MemoryError), 0)
        accepted = rt.submit(pool, lambda: 42, identity, 0)
        rt.shutdown(pool)
        self.assertTrue(rt.await_termination(pool, 5))
        self.assertEqual(thread_join_bang(accepted, 0), 42)
        rejected.assert_not_called()

    def test_queued_start_failure_publishes_and_advances(self):
        pool = rt.Executor(1, False)
        gate = threading.Event()
        rt.submit(pool, lambda: gate.wait(5), identity, 0)
        skipped = Mock()
        bad = rt.submit(pool, skipped, identity, 0)
        good = rt.submit(pool, lambda: 42, identity, 0)
        rt.shutdown(pool)
        start = rt.thread_start_bang
        failure = RuntimeError("cannot start worker")
        notified = threading.Event()
        bad.ready_callbacks.register(notified.set)

        def dispatch(job):
            if job is bad:
                raise failure
            return start(job)

        with patch.object(rt, "thread_start_bang", dispatch):
            gate.set()
            self.assertTrue(rt.await_termination(pool, 5))
        self.assertTrue(notified.wait(5))
        skipped.assert_not_called()
        self.assertEqual(thread_join_bang(good, 0), 42)
        for _ in range(2):
            with self.assertRaises(RuntimeError) as raised:
                thread_join_bang(bad, 0)()
            self.assertIs(raised.exception, failure)

    def test_close_wakes_blocked_submitter_before_job_finishes(self):
        pool = rt.Executor(1, 0)
        gate = threading.Event()
        rt.submit(pool, lambda: gate.wait(5), identity, 0)
        waiting = threading.Event()
        closed = threading.Event()
        wait = rt._wait

        def observe(condition, deadline):
            waiting.set()
            wait(condition, deadline)

        def producer():
            try:
                rt.submit(pool, lambda: None, identity, 3)
            except RuntimeError:
                closed.set()

        with patch.object(rt, "_wait", observe):
            thread = threading.Thread(target=producer)
            thread.start()
            try:
                self.assertTrue(waiting.wait(2))
                rt.shutdown(pool)
                self.assertTrue(closed.wait(2))
                self.assertFalse(rt.await_termination(pool, 0))
            finally:
                gate.set()
                thread.join(5)
        self.assertTrue(rt.await_termination(pool, 5))
