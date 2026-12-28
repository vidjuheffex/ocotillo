"""Startup buffering and writable parameters for SRFI 215."""

from collections import deque
from threading import Lock

from ocotillo.runtime.control_runtime import Parameter


def make_callback_parameter():
    """Create an exchange with a 64-message startup buffer."""

    pending = deque(maxlen=64)
    lock = Lock()

    def buffer(message):
        with lock:
            pending.append(message)

    def install(callback):
        if not callable(callback):
            raise TypeError("expected a log callback")
        if callback is not buffer:
            with lock:
                messages = list(pending)
                pending.clear()
            for message in messages:
                callback(message)
        return callback

    return Parameter(buffer, install)
