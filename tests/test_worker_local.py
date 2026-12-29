"""Worker resource identity and lifetime at native thread boundaries."""

import subprocess
import sys
import threading
import unittest

from ocotillo.runtime import eager_workers
from ocotillo.runtime import executors as rt
from ocotillo.runtime.srfi18_runtime import SchemeThread, thread_join_bang, thread_start_bang
from ocotillo.runtime.worker_local import make_worker_local


def submit(pool, thunk):
    return rt.submit(pool, thunk, lambda job: job, 0)


class WorkerLocalTests(unittest.TestCase):
    def pool(self, slots=1):
        pool = rt.Executor(slots, False)
        self.addCleanup(rt.shutdown, pool)
        return pool

    def test_two_workers_reuse_and_release_on_the_owning_thread(self):
        pool = self.pool(2)
        gate = threading.Barrier(2, timeout=5)
        opened, closed = [], []

        def initialize():
            opened.append(threading.current_thread())
            return object()

        def cleanup(value):
            closed.append((threading.current_thread(), value))

        get = make_worker_local(initialize, cleanup)

        def run():
            value = get()
            gate.wait()
            return threading.current_thread(), value

        jobs = [submit(pool, run) for _ in range(10)]
        rt.shutdown(pool)
        self.assertTrue(rt.await_termination(pool, 5))
        results = [thread_join_bang(job, 0) for job in jobs]
        self.assertEqual(len(set(opened)), 2)
        self.assertEqual(len(opened), 2)
        self.assertEqual(len({value for _, value in results}), 2)
        self.assertCountEqual(closed, set(results))

    def test_termination_includes_cleanup_outside_pool_lock(self):
        pool = self.pool()
        started, release = threading.Event(), threading.Event()

        def cleanup(value):
            started.set()
            release.wait(5)

        job = submit(pool, make_worker_local(object, cleanup))
        rt.shutdown(pool)
        try:
            self.assertTrue(started.wait(5))
            self.assertIsNotNone(thread_join_bang(job, 0))
            self.assertFalse(rt.await_termination(pool, 0))
        finally:
            release.set()
        self.assertTrue(rt.await_termination(pool, 5))

    def test_failed_cleanup_does_not_skip_dependencies(self):
        pool = self.pool()
        closed = []
        base = make_worker_local(object, closed.append)

        def fail(value):
            closed.append((value, base()))
            raise ValueError("cleanup failed")

        get = make_worker_local(base, fail)
        job = submit(pool, get)
        with self.assertLogs("ocotillo.runtime.worker_local", level="ERROR"):
            rt.shutdown(pool)
            self.assertTrue(rt.await_termination(pool, 5))
        value = thread_join_bang(job, 0)
        self.assertEqual(closed, [(value, value), value])

    def test_eager_idle_retirement(self):
        cache = eager_workers._Cache(timeout=0.1)
        closed = []
        get = make_worker_local(threading.current_thread,
                                lambda owner: closed.append((owner, threading.current_thread())))
        job = SchemeThread(get, _pooled=True)
        cache.start(job)
        owner = thread_join_bang(job, 5)
        owner.join(5)
        self.assertEqual(closed, [(owner, owner)])

    def test_dedicated_thread_and_recursive_initialization(self):
        closed = []
        get = make_worker_local(lambda: get(), closed.append)
        other = make_worker_local(object, closed.append)

        def run():
            with self.assertRaisesRegex(RuntimeError, "recursive"):
                get()
            return other()

        value = thread_join_bang(thread_start_bang(SchemeThread(run)), 5)
        self.assertEqual(closed, [value])

    def test_interpreter_exit(self):
        code = """
from ocotillo.runtime.worker_local import make_worker_local
get = make_worker_local(lambda: 'closed', print)
get()
get()
"""
        result = subprocess.run([sys.executable, "-c", code], capture_output=True,
                                check=True, text=True, timeout=15)
        self.assertEqual(result.stdout.strip(), "closed")
