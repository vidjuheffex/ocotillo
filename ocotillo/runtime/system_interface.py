"""Host process and wall-clock procedures for Scheme."""

from contextlib import contextmanager
from contextvars import ContextVar
import os
import sys
import time

from ocotillo.runtime.text import string_text

_script_file = ContextVar("scheme_script_file", default=False)


def command_line():
    from ocotillo.runtime.pairs import py_to_list

    return py_to_list(sys.argv)


def environment_variables():
    from ocotillo.runtime.pairs import cons, py_to_list

    return py_to_list(cons(key, value) for key, value in os.environ.items())


def environment_variable(name):
    return os.environ.get(string_text(name, "get-environment-variable"), False)


def _exit_status(value):
    if value is True:
        return 0
    if type(value) is int:
        return value
    return 1


def exit_process(value=True):
    raise SystemExit(_exit_status(value))


def emergency_exit(value=True):
    os._exit(_exit_status(value))


def current_second():
    """Return TAI seconds, approximating with UTC + 37 s when CLOCK_TAI is unavailable."""
    if hasattr(time, "CLOCK_TAI"):
        try:
            return time.clock_gettime(time.CLOCK_TAI)
        except OSError:
            pass
    return time.time() + 37.0


def implementation_version():
    """Return the interpreter version independently of Python's version."""
    from ocotillo import __version__

    return __version__


def host_info(field):
    """Read a platform field, returning Scheme false when unavailable."""
    import platform

    try:
        return getattr(platform.uname(), string_text(field, "host-info")) or False
    except (OSError, AttributeError):
        return False


@contextmanager
def running_script(file):
    """Expose a resolved script path only during execution of the program."""
    token = _script_file.set(str(file))
    try:
        yield
    finally:
        _script_file.reset(token)


def command_name():
    """Return a short command name, or false outside script execution."""
    if not script_file():
        return False
    return os.path.basename(sys.argv[0]) or False


def script_file():
    """Get the resolved Scheme entry point recorded before any directory changes."""
    return _script_file.get()


def script_directory():
    """Keep a trailing directory separator for script-relative path assembly."""
    path = script_file()
    return os.path.join(os.path.dirname(path), "") if path else False


def clock_ticks(clock):
    """Return nanoseconds from a host clock, or false for unsupported clocks."""
    try:
        return getattr(time, string_text(clock, "clock-ticks") + "_ns")()
    except (OSError, AttributeError, NotImplementedError):
        return False


def clock_resolution(clock):
    """Return the nominal resolution in nanoseconds for a host clock."""
    import math

    try:
        info = time.get_clock_info(string_text(clock, "clock-resolution"))
        return max(1, math.ceil(info.resolution * 1e9))
    except (ValueError, OSError, NotImplementedError):
        return False


def local_offset(seconds):
    """Resolve the UTC offset at a particular instant, including daylight saving."""
    return time.localtime(seconds).tm_gmtoff
