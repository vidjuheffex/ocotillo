"""Controlled host-side probes for the standards qualifications."""

from io import BytesIO
from threading import Event
from unittest.mock import patch

from ocotillo.runtime import ports, srfi18_runtime as threads, system_interface


def termination():
    started, finish = Event(), Event()

    def worker():
        started.set()
        finish.wait(5)

    thread = threads.thread_start_bang(threads.make_thread(worker))
    try:
        if not started.wait(5):
            raise TimeoutError("worker did not start")
        try:
            threads.thread_terminate_bang(thread)
        except NotImplementedError as exc:
            print(type(exc).__name__, exc)
    finally:
        finish.set()
        threads.thread_join_bang(thread, 5)


if __name__ == "__main__":
    termination()
    port = BytesIO(b"ab")
    print(
        "byte peek, host read, Scheme read",
        ports.peek_u8(port),
        port.read(1),
        ports.read_u8(port),
    )
    with patch.object(system_interface, "time") as clock:
        clock.clock_gettime.side_effect = OSError
        clock.time.return_value = 1000.0
        print("fallback TAI for POSIX 1000", system_interface.current_second())
