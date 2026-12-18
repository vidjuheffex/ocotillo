"""Isolated Scheme calls on reusable interpreters or spawned processes."""

import io
import pickle
import sys
import threading
import weakref
from collections import deque
from fractions import Fraction
from functools import partial
from importlib import import_module
from time import monotonic

from ocotillo import libraries, names
from . import control_runtime as control
from .exact_complex import ExactComplex
from .executors import _deadline, _wait
from .notifications import ReadyCallbacks
from .numeric_syntax import Rational
from .pairs import Pair, list_to_py
from .srfi160_runtime import NumericVector
from .srfi18_runtime import Condition, browser_tasks
from .symbols import Symbol
from .text import Character, MutableString


def _validate(value):
    """Check the entire graph, including improper tails, once per container."""
    pending = [value]
    seen = set()
    while pending:
        item = pending.pop()
        kind = type(item)
        if kind in (bool, int, float, complex, Fraction, Rational, ExactComplex, str, Symbol,
                    Character, MutableString, bytes, bytearray, NumericVector):
            continue
        if kind is tuple and not item:
            continue
        if id(item) in seen:
            continue
        seen.add(id(item))
        if kind is Pair:
            pending.extend((item.car, item.cdr))
        elif kind is list:
            pending.extend(item)
        else:
            raise TypeError(f"cannot transfer {kind.__name__} to or from a worker")


def _pack(items):
    # Only our own snapshots are decoded. Discard runtime-only ephemeron
    # associations while retaining shared references and cycles in user data.
    for item in items:
        _validate(item)
    data = io.BytesIO()
    writer = pickle.Pickler(data, protocol=5)
    writer.dispatch_table = {
        Pair: lambda p: (Pair, (None, None), (None, {"car": p.car, "cdr": p.cdr})),
        MutableString: lambda s: (MutableString, (s.data,)),
    }
    writer.dump(items)
    return data.getvalue()


def transferable_q(value):
    try:
        _pack((value,))
    except (TypeError, ValueError, RecursionError, pickle.PickleError):
        return False
    return True


def _initialize(settings):
    # Dedicated interpreter. Do not call configure(), which would write
    # interpreter-local paths back to the process-wide environment.
    libraries._settings = settings


def _invoke(spec, export, payload):
    from ocotillo.lang.module import EXPORT_TABLE

    try:
        library = libraries.find(spec)
        module = import_module(library.name)
        binding = vars(module).get(EXPORT_TABLE, {}).get(export)
        if binding is None:
            raise LookupError(f"no exported procedure {names.demunge(export)} in {library.name}")
        result = binding.value()(*pickle.loads(payload))
        items = result.items if type(result) is control.Values else (result,)
        return True, _pack(items)
    except BaseException as exc:
        # Interpreter-local exceptions may themselves contain ports or
        # procedures. Only transport a diagnostic, never a live traceback.
        return False, f"{type(exc).__name__}: {exc}"


def _backend(size, registry):
    if browser_tasks:
        from ..browser_workers import _WebWorkers

        return _WebWorkers(size)
    if sys.platform == "wasi":
        raise RuntimeError("isolated workers require desktop Python")
    from concurrent import futures

    settings = registry.configuration if registry else libraries.settings()
    options = dict(max_workers=size, initializer=_initialize, initargs=(settings,))
    if sys.version_info >= (3, 14) and hasattr(futures, "InterpreterPoolExecutor"):
        return futures.InterpreterPoolExecutor(**options)
    from multiprocessing import get_context

    return futures.ProcessPoolExecutor(mp_context=get_context("spawn"), **options)


class WorkerPool:
    def __init__(self, size, backlog, registry=None):
        self.state = _Dispatcher(size, backlog, registry)
        weakref.finalize(self, self.state.close)


class _Dispatcher:
    """Keep the backlog here so both backends can cancel undispatched jobs.

    ProcessPoolExecutor can mark more calls running than there are workers.
    Hand either backend at most one call per slot. The dispatcher never
    holds the admission lock while entering the backend or decoding data.
    """

    def __init__(self, size, backlog, registry=None):
        self.size = size
        self.limit = None if backlog is False else size + backlog
        self.closed = False
        self.active = 0
        self.queue = deque()
        self.changed = Condition()
        self.backend = _backend(size, registry)
        if browser_tasks:
            browser_tasks.start(self.run)
        else:
            threading.Thread(target=self.run, name="ocotillo-workers", daemon=True).start()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()

    def run(self):
        try:
            while True:
                with self.changed:
                    while not self.queue or self.active >= self.size:
                        if self.closed and not self.queue:
                            return
                        self.changed.wait()
                    result, args = self.queue.popleft()
                    self.active += 1
                try:
                    task = self.backend.submit(_invoke, *args)
                except Exception as exc:
                    self.finish(result, partial(control.raise_, exc.with_traceback(None)))
                else:
                    task.add_done_callback(partial(self.publish, result))
                    del task
                # An idle dispatcher must not retain the last mesh or its inputs.
                del result, args
        finally:
            self.backend.shutdown(wait=True)

    def finish(self, result, outcome):
        with self.changed:
            callbacks = result.publish(outcome)
            self.active -= 1
            self.changed.notify_all()
        for notify in callbacks:
            notify()

    def publish(self, result, task):
        try:
            success, data = task.result()
            if not success:
                raise control.SchemeError(data)
            outcome = partial(control.values, *pickle.loads(data))
        except BaseException as exc:
            outcome = partial(control.raise_, exc.with_traceback(None))
        self.finish(result, outcome)


@libraries.LibraryProcedure
def make_pool(size, backlog, *, registry=None):
    return WorkerPool(size, backlog, registry)


def pool_q(obj):
    return isinstance(obj, WorkerPool)


def _state(pool):
    if not pool_q(pool):
        raise TypeError("expected a worker pool")
    return pool.state


class _Result:
    """Publish worker outcomes and claim notifications under the pool lock."""

    def __init__(self, changed):
        self.changed = changed
        self.outcome = None
        self.ready_callbacks = ReadyCallbacks(changed)

    def publish(self, outcome):
        self.outcome = outcome
        return self.ready_callbacks.claim()

    def wait(self, timeout):
        deadline = _deadline(timeout)
        with self.changed:
            while self.outcome is None:
                if deadline is not None and monotonic() >= deadline:
                    return False
                _wait(self.changed, deadline)
            return self.outcome


def submit(handle, library, export, args, wrap, timeout):
    pool = _state(handle)
    deadline = _deadline(timeout)
    parts, _ = list_to_py(library)
    if not parts or not all(type(p) is Symbol or (type(p) is int and p >= 0) for p in parts):
        raise TypeError("expected a nonempty Scheme library name")
    if type(export) is not Symbol:
        raise TypeError("expected an exported procedure name")
    spec = tuple(names.munge(p.name) if type(p) is Symbol else p for p in parts)
    name = names.munge(export.name)
    payload = _pack(tuple(list_to_py(args)[0]))
    result = _Result(pool.changed)
    future = wrap(result.wait, result.ready_callbacks.register)
    with pool.changed:
        waited = False
        while True:
            if pool.closed:
                raise RuntimeError("worker pool is shut down")
            expired = deadline is not None and monotonic() >= deadline
            if waited and expired:
                return False
            if pool.limit is None or pool.active + len(pool.queue) < pool.limit:
                pool.queue.append((result, (spec, name, payload)))
                pool.changed.notify_all()
                return future
            if expired:
                return False
            _wait(pool.changed, deadline)
            waited = True


def cancel_pending(pool):
    pool = _state(pool)
    callbacks = []
    with pool.changed:
        count = len(pool.queue)
        while pool.queue:
            result, _ = pool.queue.popleft()
            error = control.SchemeError("worker job cancelled before dispatch")
            callbacks.extend(result.publish(partial(control.raise_, error)))
        pool.changed.notify_all()
    for notify in callbacks:
        notify()
    return count


def shutdown(pool):
    _state(pool).close()


def closed(pool):
    pool = _state(pool)
    with pool.changed:
        return pool.closed


def await_termination(pool, timeout):
    pool = _state(pool)
    deadline = _deadline(timeout)
    with pool.changed:
        while not pool.closed or pool.active or pool.queue:
            if deadline is not None and monotonic() >= deadline:
                return False
            _wait(pool.changed, deadline)
        return True
