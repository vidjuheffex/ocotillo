"""Check executor worker reuse, isolation, admission and shutdown."""

import gc
import threading
import unittest
import weakref
from contextvars import ContextVar
from unittest.mock import Mock, patch

from ocotillo.runtime import executors as rt
from ocotillo.runtime.srfi18_runtime import thread_join_bang


def identity(worker):
    return worker


class ExecutorTests(unittest.TestCase):
    def test_native_reuse_and_context_isolation(self):
        pool = rt.Executor(1, 0)
        self.addCleanup(rt.shutdown, pool)
        context = ContextVar("job", default=None)
        threads = []

        def run():
            threads.append(threading.current_thread())
            self.assertIsNone(context.get())
            context.set(42)
            return len(threads)

        for index in range(10):
            job = rt.submit(pool, run, identity, 0)
            self.assertEqual(thread_join_bang(job, 5), index + 1)
        self.assertEqual(len(set(threads)), 1)
        rt.shutdown(pool)
        self.assertTrue(rt.await_termination(pool, 5))
        threads[0].join(5)
        self.assertFalse(threads[0].is_alive())

    def test_abandoned_idle_executor_releases_workers(self):
        pool = rt.Executor(1, 0)
        job = rt.submit(pool, threading.current_thread, identity, 0)
        worker = thread_join_bang(job, 5)
        handle = weakref.ref(pool)
        del pool, job
        gc.collect()
        worker.join(5)
        self.assertIsNone(handle())
        self.assertFalse(worker.is_alive())

    def test_two_workers_drain_queue_without_replacement(self):
        pool = rt.Executor(2, False)
        gate = threading.Barrier(2, timeout=5)

        def run():
            gate.wait()
            return threading.current_thread()

        jobs = [rt.submit(pool, run, identity, 0) for _ in range(20)]
        rt.shutdown(pool)
        self.assertTrue(rt.await_termination(pool, 5))
        workers = {thread_join_bang(job, 0) for job in jobs}
        self.assertEqual(len(workers), 2)
        for worker in workers:
            worker.join(5)
            self.assertFalse(worker.is_alive())

    def test_observer_does_not_occupy_the_released_slot(self):
        pool = rt.Executor(1, 0)
        self.addCleanup(rt.shutdown, pool)
        gate = threading.Event()
        first = rt.submit(pool, lambda: gate.wait(5), identity, 0)
        delivered = threading.Event()
        results = []

        def observe():
            try:
                child = rt.submit(pool, lambda: 42, identity, 0)
                results.append(thread_join_bang(child, 2, False))
            finally:
                delivered.set()

        first.ready_callbacks.register(observe)
        gate.set()
        self.assertTrue(delivered.wait(5))
        self.assertEqual(results, [42])

    def test_notifier_start_failure_still_delivers(self):
        pool = rt.Executor(1, 0)
        self.addCleanup(rt.shutdown, pool)
        gate, delivered = threading.Event(), threading.Event()
        job = rt.submit(pool, lambda: gate.wait(5), identity, 0)
        job.ready_callbacks.register(delivered.set)
        with patch.object(rt, "_start_worker", side_effect=RuntimeError):
            gate.set()
            self.assertTrue(delivered.wait(5))
        self.assertTrue(thread_join_bang(job, 0))

    def test_admission_failure_leaves_capacity(self):
        pool = rt.Executor(1, 0)
        rejected = Mock()
        with patch.object(threading.Thread, "start", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                rt.submit(pool, rejected, identity, 0)
        with self.assertRaises(MemoryError):
            rt.submit(pool, rejected, Mock(side_effect=MemoryError), 0)
        accepted = rt.submit(pool, lambda: 42, identity, 0)
        rt.shutdown(pool)
        self.assertTrue(rt.await_termination(pool, 5))
        self.assertEqual(thread_join_bang(accepted, 0), 42)
        rejected.assert_not_called()

    @patch.object(rt, "browser_tasks", True)
    def test_browser_queued_start_failure_publishes_and_advances(self):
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
