"""Bounded FIFO dispatch using Ocotillo's SRFI 18 worker contexts."""

import threading
from collections import deque
from contextvars import Context
from functools import partial
from queue import SimpleQueue
from time import monotonic
from weakref import finalize, ref

from . import control_runtime, worker_local
from .srfi18_runtime import (
    Condition, SchemeThread, SchemeTime, browser_tasks, current_thread, thread_start_bang,
)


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
        super().__init__(run, _pooled=not browser_tasks)
        self.pool = pool

    def _check_blocking_join(self):
        # Use actual worker identity. The dynamic executor may have changed.
        pool = self.pool
        caller = current_thread()
        if (pool is not None and pool.slots == 1
                and isinstance(caller, _Job) and caller.pool is pool):
            raise RuntimeError("cannot wait indefinitely for work on the same single-slot executor")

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


def _drain(queue):
    # Keep only the queue alive while idle. A finalizer can then wake us
    # even if the owner drops the last reference without explicit shutdown.
    while True:
        job = queue.get()
        if job is None:
            queue.put(None)  # pass shutdown to the other idle workers
            return
        try:
            Context().run(job._run_on_shared_thread)
        finally:
            del job


def _worker(queue, owner):
    try:
        _drain(queue)
    finally:
        worker_local.close_resources()
        # Only job workers participate in termination. Observers may
        # themselves wait for the executor to terminate.
        pool = owner() if owner is not None else None
        if pool is not None:
            with pool.changed:
                pool.workers -= 1
                pool.changed.notify_all()


def _start_worker(queue, owner=None):
    worker = threading.Thread(target=_worker, args=(queue, owner), daemon=True)
    Context().run(worker.start)


def _deliver(callbacks):
    for notify in callbacks:
        notify()


class Executor:
    def __init__(self, slots, backlog):
        self.slots = slots
        self.limit = None if backlog is False else slots + backlog
        self.changed = Condition()
        self.closed = False
        self.outstanding = 0
        self.workers = 0
        if browser_tasks:
            self.queue = deque()
        else:
            self.queue = SimpleQueue()
            self.stop = finalize(self, self.queue.put, None)
            self.notifications = None
            self.stop_notifications = None

    def dispatch(self, job):
        if browser_tasks:
            if self.outstanding < self.slots:
                thread_start_bang(job)
            else:
                self.queue.append(job)
            return

        # Start before enqueueing: a failed start must not commit a job.
        if self.workers < self.slots and self.workers <= self.outstanding:
            _start_worker(self.queue, ref(self))
            self.workers += 1
        self.queue.put(job)

    def _notify(self, callbacks):
        # An observer may submit and wait for another job on this pool.
        # Keep it off the job workers, including for a single-slot pool.
        delivery = SchemeThread(partial(_deliver, tuple(callbacks)), _pooled=True)
        if self.notifications is None:
            queue = SimpleQueue()
            stop = finalize(self, queue.put, None)
            try:
                _start_worker(queue)
            except RuntimeError:
                # Already committed: deliver inline after releasing the lock.
                stop.detach()
                return
            self.notifications = queue
            self.stop_notifications = stop
        self.notifications.put(delivery)
        callbacks.clear()

    def _stop_if_drained(self):
        if self.closed and not self.outstanding:
            self.stop()
            if self.stop_notifications is not None:
                self.stop_notifications()

    def release_slot(self, callbacks):
        self.outstanding -= 1
        if browser_tasks:
            self._start_next(callbacks)
        else:
            if callbacks:
                self._notify(callbacks)
            self._stop_if_drained()
        self.changed.notify_all()

    def _start_next(self, callbacks):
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
        pool.dispatch(job)
        pool.outstanding += 1
        return future


def shutdown(pool):
    with pool.changed:
        pool.closed = True
        if not browser_tasks:
            pool._stop_if_drained()
        pool.changed.notify_all()


def closed(pool):
    with pool.changed:
        return pool.closed


def await_termination(pool, timeout):
    deadline = _deadline(timeout)
    with pool.changed:
        while not pool.closed or pool.outstanding or pool.workers:
            if deadline is not None and monotonic() >= deadline:
                return False
            _wait(pool.changed, deadline)
        return True
