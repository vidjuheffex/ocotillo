"""Bounded FIFO dispatch using Ocotillo's SRFI 18 worker contexts."""

import threading
from collections import deque
from functools import partial
from time import monotonic

from . import control_runtime
from .srfi18_runtime import Condition, SchemeThread, SchemeTime, thread_start_bang


def _deadline(timeout):
    if timeout is False:
        return None
    if isinstance(timeout, SchemeTime):
        return timeout.seconds
    try:
        return monotonic() + float(timeout)
    except OverflowError:  # A finite exact interval beyond the float range.
        return float("inf")


def _wait(condition, deadline):
    if deadline is None:
        condition.wait()
    else:
        condition.wait(min(threading.TIMEOUT_MAX, max(0, deadline - monotonic())))


class _Job(SchemeThread):
    def __init__(self, pool, run):
        super().__init__(run)
        self.pool = pool

    def _publish(self):
        # Lock order is always pool then job. Readers can observe readiness
        # immediately, but admission cannot observe stale capacity.
        pool, self.pool = self.pool, None
        with pool.changed:
            callbacks = list(super()._publish())
            pool.release_slot(callbacks)
        return callbacks

    def failed_to_start(self, error):
        self.pool = None
        self.result = partial(control_runtime.raise_, error)
        return super()._publish()


class Executor:
    def __init__(self, slots, backlog):
        self.slots = slots
        self.limit = None if backlog is False else slots + backlog
        self.changed = Condition()
        self.closed = False
        self.outstanding = 0
        self.queue = deque()

    def release_slot(self, callbacks):
        self.outstanding -= 1
        while self.queue:
            job = self.queue.popleft()
            try:
                thread_start_bang(job)
            except Exception as error:
                # Already committed. Publish a failed future and transfer
                # the same slot onward, even after repeated start failures.
                callbacks.extend(job.failed_to_start(error))
                self.outstanding -= 1
            else:
                break
        self.changed.notify_all()


def executor_q(obj):
    return isinstance(obj, Executor)


def make_executor(slots, backlog):
    return Executor(slots, backlog)


def submit(pool, run, wrap, timeout):
    deadline = _deadline(timeout)
    with pool.changed:
        waited = False
        while True:
            if pool.closed:
                raise RuntimeError("executor is shut down")
            expired = deadline is not None and monotonic() >= deadline
            if waited and expired:
                return False
            if pool.limit is None or pool.outstanding < pool.limit:
                break
            if expired:
                return False
            _wait(pool.changed, deadline)
            waited = True

        # Capture parameter bindings here, including for queued jobs. Build
        # the Scheme record before committing any work or exposing it.
        job = _Job(pool, run)
        future = wrap(job)
        if pool.outstanding < pool.slots:
            thread_start_bang(job)
        else:
            pool.queue.append(job)
        pool.outstanding += 1
        return future


def shutdown(pool):
    with pool.changed:
        pool.closed = True
        pool.changed.notify_all()


def closed(pool):
    with pool.changed:
        return pool.closed


def await_termination(pool, timeout):
    deadline = _deadline(timeout)
    with pool.changed:
        while not pool.closed or pool.outstanding:
            if deadline is not None and monotonic() >= deadline:
                return False
            _wait(pool.changed, deadline)
        return True
