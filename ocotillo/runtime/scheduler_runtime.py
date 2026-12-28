"""Connect (ocotillo scheduler) to the host's context-local binding."""

import sys

from ocotillo.runtime.cooperative import scheduler_required
from ocotillo.scheduler import _selection, current_scheduler, use_scheduler

__all__ = ["current", "enter", "leave", "scheduler_required"]

# Let dynamic-wind delegate to the resumable thunk across pending waits.
_Z_cooperative = True


def current():
    scheduler = current_scheduler()
    return False if scheduler is None else scheduler


def enter(scheduler):
    if sys.platform == "emscripten":
        raise RuntimeError("with-scheduler requires desktop Python")
    for method in ("call_soon", "call_soon_threadsafe", "call_later"):
        if not callable(getattr(scheduler, method, None)):
            raise TypeError("with-scheduler expects a scheduler")
    # Rebinding the current Qt host must preserve its worker policy.
    active, workers = _selection()
    scope = use_scheduler(scheduler, worker_producers=active is scheduler and workers)
    scope.__enter__()
    return scope


def leave(scope):
    scope.__exit__(None, None, None)
