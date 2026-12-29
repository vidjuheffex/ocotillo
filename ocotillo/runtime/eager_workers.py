"""Reuse idle native threads without queuing eager futures behind busy ones."""

import atexit
import os
import threading
from contextvars import Context

from . import worker_local
from .srfi18_runtime import SchemeThread, browser_tasks, thread_start_bang

__all__ = ["start_worker"]


class _Cache:
    def __init__(self, limit=8, timeout=30):
        self.limit = limit
        self.timeout = timeout
        self.lock = threading.Lock()
        self.idle = {}

    def start(self, job):
        # Assignment and retirement compete under the same lock. Reuse the
        # most recently idle thread so a burst's other workers can expire.
        with self.lock:
            if self.idle:
                wake, (slot, _) = self.idle.popitem()
                slot.append(job)
                wake.notify()
                return

        # A parent may be waiting for this job. Never wait for a free slot.
        worker = threading.Thread(target=self._serve, args=([job],), daemon=True)
        Context().run(worker.start)

    def _serve(self, slot):
        try:
            self._run_jobs(slot)
        finally:
            worker_local.close_resources()

    def _run_jobs(self, slot):
        wake = threading.Condition(self.lock)
        while True:
            # Pop before invoking: even an idle thread's target arguments
            # must not retain the first job or its result.
            Context().run(slot.pop()._run_on_shared_thread)
            with self.lock:
                if len(self.idle) >= self.limit:
                    return
                self.idle[wake] = (slot, threading.current_thread())
                wake.wait_for(lambda: slot or wake not in self.idle, self.timeout)
                if not slot:
                    self.idle.pop(wake, None)
                    return

    def retire_idle(self):
        with self.lock:
            threads = [thread for _, thread in self.idle.values()]
            for wake in self.idle:
                wake.notify()
            self.idle.clear()
        for thread in threads:
            thread.join()


_cache = _Cache()


@atexit.register
def _retire_idle():
    _cache.retire_idle()


def _after_fork():
    # Neither an inherited lock nor an idle thread survives a fork reliably.
    global _cache
    _cache = _Cache()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def start_worker(run):
    """Start one fresh Scheme job using the host's worker mechanism."""
    if browser_tasks:
        return thread_start_bang(SchemeThread(run))
    job = SchemeThread(run, _pooled=True)
    _cache.start(job)
    return job
