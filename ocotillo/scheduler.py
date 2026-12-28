"""Desktop event-loop integration for Ocotillo hosts.

Use ScheduledHandler at a signal or event boundary. use_scheduler binds
the loop for Scheme async producers created directly by a Python host.
Importing this module never starts or replaces an event loop.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar, copy_context
from threading import get_ident
from typing import Protocol

from ocotillo.runtime import control_runtime as control
from ocotillo.runtime.cooperative import Machine, Parked, _Outcome
from ocotillo.runtime.srfi18_runtime import make_mutex

__all__ = ["Scheduler", "ScheduledHandler", "current_scheduler", "use_scheduler"]

_Callback = Callable[[], None]


class _Timer(Protocol):
    def cancel(self) -> None: ...


class Scheduler(Protocol):
    """Queue callbacks on one owner thread. Never invoke them inline.

    An asyncio event loop already implements these three operations. Only
    call_soon_threadsafe may be called from another thread.
    """

    def call_soon(self, callback: _Callback, /) -> object: ...
    def call_later(self, seconds: float, callback: _Callback, /) -> _Timer: ...
    def call_soon_threadsafe(self, callback: _Callback, /) -> object: ...


_binding = ContextVar("ocotillo_scheduler", default=None)


@contextmanager
def use_scheduler(scheduler: Scheduler, *, worker_producers: bool = False):
    """Bind a host for this dynamic extent. Nested bindings restore on exit.

    With worker_producers, async runs on the existing SRFI worker backend
    while the host owns resumptions of the surrounding event handler.
    """
    token = _binding.set((get_ident(), scheduler, worker_producers))
    try:
        yield scheduler
    finally:
        _binding.reset(token)


def _selection():
    binding = _binding.get()
    # A copied Python context can also arrive on a pool thread.
    if binding is not None and binding[0] == get_ident():
        return binding[1], binding[2]
    if sys.platform != "emscripten":
        import asyncio

        try:
            return asyncio.get_running_loop(), False
        except RuntimeError:
            pass
    return None, False


def current_scheduler() -> Scheduler | None:
    """The explicit host, the running desktop asyncio loop, or None."""
    return _selection()[0]


class _Closed(BaseException):
    """Unwind Scheme cleanups without delivering disposal as a Scheme error."""


class _Run:
    """One Scheme invocation. Only its owner thread touches continuation state."""

    def __init__(self, scheduler, callback):
        self.scheduler = scheduler
        self.machine = Machine(callback)
        self.parked = None
        self.withdraw = self.timer = None

    def _detach(self):
        parked, self.parked = self.parked, None
        withdraw, self.withdraw = self.withdraw, None
        timer, self.timer = self.timer, None
        if timer is not None:
            timer.cancel()
        if withdraw is not None:
            withdraw()
        return parked

    def _arm(self, state, wake):
        self.parked = state
        wait = state.wait

        def deliver():
            # An already queued timeout or producer notification can arrive
            # after disposal, or even during the next wait on this invocation.
            if self.parked is state:
                wake()

        def ready(_future):
            self.scheduler.call_soon_threadsafe(deliver)

        self.withdraw = wait.register(wait.future, ready)
        if wait.delay is not None:
            self.timer = self.scheduler.call_later(wait.delay, deliver)

    def step(self, wake):
        parked = self._detach()
        state = self.machine.advance() if parked is None else parked.resume()
        while isinstance(state, Parked):
            try:
                self._arm(state, wake)
            except BaseException as error:
                self._detach()
                state = state.resume(error=error)
            else:
                return None
        return state

    def cancel(self, reason):
        state = self._detach()
        while isinstance(state, Parked):
            state = state.resume(error=reason)


def _run_asyncio(thunk):
    """Own a desktop loop for one Scheme entry point and its child tasks."""
    if sys.platform == "emscripten":
        raise RuntimeError("run-asyncio requires desktop Python")
    if current_scheduler() is not None:
        raise RuntimeError("run-asyncio cannot nest inside an active scheduler")

    import asyncio

    async def main():
        run = _Run(asyncio.get_running_loop(), thunk)
        ready = asyncio.Event()
        try:
            while (result := run.step(ready.set)) is None:
                await ready.wait()
                ready.clear()
            return result.value
        except BaseException as error:
            run.cancel(error)
            raise

    try:
        # An explicit factory leaves any idle host loop installed by Python alone.
        return asyncio.run(main(), loop_factory=asyncio.new_event_loop)
    except Exception as error:
        # The root runs with its own handler stack. Deliver the original
        # Scheme object to handlers in the caller's restored environment.
        return control.raise_(control._payload(error))


def _direct(step):
    return step()


class ScheduledHandler:
    """Bind a scheduler for each invocation and resume it on the same host.

    Create and call this handler on the owner thread. The optional batch
    function must invoke its step once, synchronously. Close the handler
    when the signal owner is disposed.
    """

    def __init__(self, scheduler: Scheduler, *, batch=_direct, worker_producers=False):
        self.scheduler = scheduler
        self.batch = batch
        self.worker_producers = worker_producers
        self.pending = set()
        self.closed = False

    def __call__(self, callback):
        if not self.closed:
            _HandlerCall(self, callback).resume()

    def close(self, *_):
        if self.closed:
            return
        self.closed = True
        with ExitStack() as cleanup:
            for call in self.pending:
                cleanup.callback(call.cancel)


class _HandlerCall:
    """Retain the handler's binding and Python context across owner turns."""

    def __init__(self, handler, callback):
        self.handler = handler
        self.callback = callback
        self.run = None
        with use_scheduler(handler.scheduler, worker_producers=handler.worker_producers):
            self.context = copy_context()

    def resume(self):
        self.handler.pending.discard(self)
        if self.handler.closed:
            return
        try:
            while True:
                self.woken = False
                self.context.run(self.handler.batch, self._step)
                if not self.woken or self.handler.closed:
                    break
        finally:
            # Flushing a batch can destroy the owner. Wait until the context
            # has exited before re-entering it to unwind a suspended call.
            if self.run is not None and self.run.parked is not None:
                if self.handler.closed:
                    self.cancel()
                else:
                    self.handler.pending.add(self)

    def _step(self):
        if self.run is None:
            # The first snapshot includes bindings installed by the host batch.
            self.run = _Run(self.handler.scheduler, self.callback)
        self.run.step(self._wake)

    def _wake(self):
        if self in self.handler.pending:
            self.resume()
        else:
            # A modal dialog may pump the loop during batch flush. Finish
            # this batch before running the next one in the same context.
            self.woken = True

    def _unwind(self):
        try:
            self.run.cancel(_Closed())
        except _Closed:
            pass

    def cancel(self):
        self.handler.pending.discard(self)
        self.context.run(self._unwind)


_running = set()


def _start_async(thunk, start_worker, make_pending):
    scheduler, workers = _selection()
    if scheduler is None or workers:
        return start_worker(thunk)

    import asyncio

    outcome = _Outcome()
    future = make_pending(False, make_mutex(), True, outcome.wait, outcome.callbacks.register)
    run = _Run(scheduler, thunk)
    context = copy_context()

    def fail(error):
        reason = control._payload(error)
        outcome.publish(lambda: control.raise_(reason))

    def step():
        outcome.start = None
        try:
            result = run.step(wake)
        except BaseException as error:
            fail(error)
        else:
            if result is not None:
                outcome.publish(lambda: result.value)

    # Synchronous demand may run the first turn before its queued callback.
    # Share the same context with subsequent turns and never run it twice.
    outcome.start = lambda: context.run(step)

    if isinstance(scheduler, asyncio.AbstractEventLoop):
        # Preserve native task cancellation, asyncio.current_task() and loop
        # shutdown. Subscription and timeout handling are shared with hosts.
        signal = asyncio.Event()

        def wake():
            signal.set()

        async def execute():
            if outcome.start is not None:
                step()
            while run.parked is not None:
                await signal.wait()
                signal.clear()
                step()

        def finished(task):
            _running.discard(task)
            outcome.start = None
            if outcome.result is None:
                try:
                    task.result()
                except BaseException as error:
                    try:
                        run.cancel(error)
                    except BaseException as reason:
                        fail(reason)
                    else:
                        fail(error)

        task = scheduler.create_task(execute(), context=context)
        _running.add(task)
        task.add_done_callback(finished, context=context)
    else:
        def wake():
            context.run(step)

        def begin():
            if outcome.start is not None:
                wake()

        scheduler.call_soon(begin)
    return future
