"""Scheme-facing diagnostics for uncaught command-line errors."""

from collections import deque
from pathlib import Path
from traceback import walk_tb

from ocotillo import libraries, names
from ocotillo.runtime.control_runtime import ContinuationError, SchemeError, SchemeRaise
from ocotillo.runtime.printer import display_string, write_string


def _location(path, line, name=None):
    """Show project paths relative to the directory where the command ran."""
    path = Path(path)
    try:
        path = path.relative_to(Path.cwd())
    except (ValueError, OSError):
        pass
    where = f"{path}:{line}" if line else str(path)
    if name and not name.startswith(("<", names.PRIVATE)) and name != "lambda_":
        return f"{names.demunge(name)} ({where})"
    return where


def _frame(frame, line, entry):
    """Recover a direct call site or a cached procedure's definition."""
    code = frame.f_code
    path = Path(code.co_filename)
    if path == entry or path.suffix in (".scm", ".sld", ".ss"):
        return _location(path, line, code.co_name)
    if path.suffix == ".py" and (cached := libraries.cached_location(frame)):
        source, first = cached
        if source:
            return _location(source, first, code.co_name)
    return None


def _message(error, origin, scheme_frame):
    """Render Scheme values using write syntax and retain foreign exception types."""
    if isinstance(error, SchemeError):
        parts = [display_string(error.message), *(write_string(x) for x in error.irritants)]
        return "Error: " + " ".join(parts)
    if isinstance(error, SchemeRaise):
        return "Uncaught exception: " + write_string(error.payload)
    if isinstance(error, SyntaxError):
        if error.filename and Path(error.filename).suffix == ".py":
            return f"{type(error).__name__}: {error}"
        return f"Syntax error: {error.msg}"
    if scheme_frame and isinstance(error, NameError) and error.name:
        return f"Error: unbound identifier {names.demunge(error.name)}"

    if not origin.startswith("ocotillo.") or isinstance(error, (OSError, ImportError)):
        return f"{type(error).__name__}: {error}"
    if isinstance(error, (ArithmeticError, TypeError, ValueError, LookupError, NameError,
                          ContinuationError)):
        return f"Error: {error}"
    # RuntimeError also covers rejected operations such as joining oneself.
    label = "Internal Ocotillo error"
    if origin.startswith("ocotillo.runtime.") and isinstance(error, RuntimeError):
        label = "Ocotillo runtime error"
    return f"{label}: {type(error).__name__}: {error}\nRun again with --traceback for details."


def diagnostic(error, filename=None):
    """Format one exception, with the innermost surviving Scheme frame first."""
    try:
        entry = Path(filename).resolve() if filename else None
        frames = deque(maxlen=20)
        origin = ""
        location = None
        for frame, line in walk_tb(error.__traceback__):
            origin = frame.f_globals.get("__name__", "")
            location = _frame(frame, line, entry)
            if location:
                frames.append(location)
        if isinstance(error, SyntaxError) and error.filename:
            path = Path(error.filename)
            if path == entry or path.suffix in (".scm", ".sld", ".ss"):
                frames.append(_location(path, error.lineno))
        message = _message(error, origin, location is not None)
        if frames:
            message += "\n\n" + "\n".join(f"  at {place}" for place in reversed(frames))
        return message
    except Exception:
        # A foreign irritant can itself fail while being printed.
        return f"{type(error).__name__}: unable to display error. Run again with --traceback."
