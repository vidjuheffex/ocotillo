"""Cooperative SRFI 18 operations on Pyodide's switchable Wasm stacks.

Each turn runs to the next explicit suspension. Checking a predicate and
registering its waiter are atomic on this one event loop. No native lock
may be held across run_sync, even by a stack waiting for another stack.
"""

import asyncio
from collections import deque
from contextlib import nullcontext
from time import monotonic

from pyodide.ffi import can_run_sync, run_sync

# Keep even a discarded eager future alive until its dynamic exits have run.
_running = set()


def require_switching():
    if not can_run_sync():
        raise RuntimeError("browser concurrency requires a JSPI-enabled Pyodide call")


def start(function):
    require_switching()

    async def run():
        function()

    task = asyncio.ensure_future(run())
    _running.add(task)
    task.add_done_callback(_running.discard)


def sleep(seconds):
    require_switching()
    run_sync(asyncio.sleep(seconds))


class Condition(nullcontext):
    """A turn already excludes other stacks. Only wait yields control."""

    def __init__(self):
        super().__init__()
        self.waiters = deque()

    def wait(self, timeout=None):
        require_switching()
        loop = asyncio.get_event_loop()
        signal = loop.create_future()
        self.waiters.append(signal)
        timer = None

        def expire():
            # JS timers accept only a signed 32-bit millisecond delay.
            nonlocal timer
            if signal.done():
                return
            remaining = deadline - monotonic()
            if remaining <= 0:
                signal.set_result(False)
            else:
                timer = loop.call_later(min(remaining, 2_000_000), expire)

        try:
            if timeout is not None:
                deadline = monotonic() + timeout
                expire()
            return run_sync(signal)
        finally:
            if timer is not None:
                timer.cancel()
            self.waiters.remove(signal)

    def notify(self, count=1):
        for signal in self.waiters:
            if count == 0:
                break
            if not signal.done():
                signal.set_result(True)
                count -= 1

    def notify_all(self):
        self.notify(len(self.waiters))


class Lock:
    def __init__(self):
        self.available = Condition()
        self.locked = False

    def acquire(self, blocking=True, timeout=None):
        deadline = None if timeout is None else monotonic() + timeout
        while self.locked:
            if not blocking:
                return False
            remaining = None if deadline is None else deadline - monotonic()
            if remaining is not None and remaining <= 0:
                return False
            if not self.available.wait(remaining):
                return False
        self.locked = True
        return True

    def release(self):
        if not self.locked:
            raise RuntimeError("release unlocked lock")
        self.locked = False
        self.available.notify()
