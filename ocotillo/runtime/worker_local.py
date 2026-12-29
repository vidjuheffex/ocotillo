"""Resources owned by a native worker or a single browser task."""

import atexit
import logging
import os

from .control_runtime import StackLocal

_local = StackLocal()
_initializing = object()


def make_worker_local(initialize, cleanup):
    key = object()

    def get():
        entries = getattr(_local, "entries", None)
        if entries is None:
            entries = _local.entries = {}
        if key in entries:
            entry = entries[key]
            if entry is _initializing:
                raise RuntimeError("recursive worker-local initialization")
            return entry[1]
        if getattr(_local, "closing", False):
            raise RuntimeError("cannot initialize a worker-local resource during cleanup")

        entries[key] = _initializing
        try:
            value = initialize()
        finally:
            # Retry after failure. Insert successful resources in completion
            # order so a resource can use its dependencies during cleanup.
            del entries[key]
        entries[key] = (cleanup, value)
        return value

    return get


def close_resources():
    entries = getattr(_local, "entries", None)
    if not entries:
        return
    _local.closing = True
    try:
        while entries:
            _, (cleanup, value) = entries.popitem()
            try:
                cleanup(value)
            except BaseException:
                logging.getLogger(__name__).exception("worker-local cleanup failed")
    finally:
        _local.closing = False


def _after_fork():
    global _local
    _local = StackLocal()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)

# The interpreter's main thread has no worker loop.
atexit.register(close_resources)
