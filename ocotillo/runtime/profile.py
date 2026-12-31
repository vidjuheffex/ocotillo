"""Desktop profiling for emitted Scheme procedures and the compiler."""

import sys
import threading
import weakref
from collections import defaultdict
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from pathlib import Path
from types import CodeType

from ocotillo import libraries, names
from ocotillo.lang import ir

_active = ContextVar("ocotillo_profiling", default=False)
_origins = {}
_root = Path(__file__).resolve().parents[1]


def _register(code, node, path, line, kind, *, locations=None):
    """Remember identity without retaining old modules or reload revisions."""
    name = names.demunge(node.name) if isinstance(node, ir.Define) else "<form>"
    label = f"{name} [{kind}] {path}:{line}"

    def visit(item):
        key = id(item)
        if item.co_name != "<module>":
            source = label
            if kind != "CPS":
                parts = item.co_qualname.split(".<locals>.")
                procedure = "/".join(map(names.demunge, parts))
                if node is None:
                    file, first = (locations or {}).get(parts[0], (path, item.co_firstlineno))
                else:
                    file, first = path, line
                source = f"{procedure} [{kind}] {file}:{first}"
            _origins[key] = (weakref.ref(item, lambda _: _origins.pop(key, None)), source)
        for child in item.co_consts:
            if isinstance(child, CodeType):
                visit(child)

    visit(code)


def enable_profile_locations():
    """Track code emitted after a Scheme import, before the thunk starts."""
    libraries.profile_code.set(_register)


def _classify(code):
    origin = _origins.get(id(code))
    if origin and origin[0]() is code:
        return "Scheme", origin[1]
    path = Path(code.co_filename)
    if code.co_name == "<module>":
        return None, None
    label = f"{path.name}:{code.co_firstlineno} {code.co_name}"
    if path.suffix in (".scm", ".sld", ".ss") or path.name == "<python-cps>":
        return "Scheme", f"{names.demunge(code.co_name)} {path}:{code.co_firstlineno}"
    if path == Path(__file__):
        return None, None
    if path == _root / "lang" / "python_cps.py":
        owner = code.co_qualname.split(".")[0]
        if owner in ("_compile", "_outline", "_private_functions", "_guard_public", "_resolver"):
            return "Compiler", label
        return "Runtime", label
    if path.parent == _root / "runtime" or path == _root / "lang" / "python_cps_dynamic.py":
        return "Runtime", label
    if path.parent == _root / "lang" or path == _root / "libraries.py" or path.name == "ast.py":
        return "Compiler", label
    return None, None


def _timings(profiler, runtime, compiler):
    # pstats merges distinct generated functions with identical file, line and name.
    groups = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    for entry in profiler.getstats():
        if isinstance(entry.code, str):
            if compiler and entry.code == "<built-in method builtins.compile>":
                group, label = "Compiler", "Python compile"
            else:
                continue
        else:
            group, label = _classify(entry.code)
        if group:
            row = groups[group][label]
            row[0] += entry.callcount
            row[1] += entry.inlinetime
            if runtime and group == "Scheme":
                for call in entry.calls or ():
                    if isinstance(call.code, str):
                        continue
                    target, operation = _classify(call.code)
                    if target == "Runtime":
                        edge = groups["Scheme to runtime"][f"{label} -> {operation}"]
                        edge[0] += call.callcount
                        edge[1] += call.inlinetime
    for group in ("Scheme", "Runtime", "Scheme to runtime", "Compiler"):
        if not (compiler if group == "Compiler" else runtime):
            continue
        rows = groups[group]
        thread = threading.current_thread()
        suffix = "" if thread is threading.main_thread() else f" ({thread.name} {thread.ident})"
        print(f"[{group}]    self ms      calls  location{suffix}", file=sys.stderr)
        for label, (calls, seconds) in sorted(rows.items(), key=lambda r: -r[1][1])[:25]:
            print(f"         {seconds * 1000:10.3f} {calls:10d}  {label}", file=sys.stderr)


@contextmanager
def _memory_report():
    """Preserve an existing process-wide tracemalloc session."""
    import tracemalloc

    owned = not tracemalloc.is_tracing()
    if owned:
        tracemalloc.start()
    try:
        before = tracemalloc.take_snapshot()
        try:
            yield
        finally:
            current, peak = tracemalloc.get_traced_memory()
            growth = tracemalloc.take_snapshot().compare_to(before, "lineno")
            print(f"[Memory] traced bytes {current} current, {peak} peak", file=sys.stderr)
            for stat in sorted(growth, key=lambda s: -s.size_diff)[:15]:
                if stat.size_diff > 0:
                    print(f"{stat.size_diff:+12d} bytes  {stat.traceback[0]}", file=sys.stderr)
    finally:
        if owned:
            tracemalloc.stop()


@contextmanager
def profile(runtime=True, compiler=False, memory=False):
    """Share the outer recording when a profiled program profiles a thunk."""
    if _active.get() == threading.get_ident():
        yield
        return
    if not (runtime or compiler or memory):
        yield
        return
    if not (runtime or compiler):
        with _memory_report():
            yield
        return

    import cProfile

    profiler = cProfile.Profile()
    token = _active.set(threading.get_ident())
    observer = libraries.profile_code.set(_register if runtime else libraries.profile_code.get())
    try:
        with _memory_report() if memory else nullcontext():
            profiler.enable()
            try:
                yield
            finally:
                profiler.disable()
    finally:
        libraries.profile_code.reset(observer)
        _active.reset(token)
        _timings(profiler, runtime, compiler)


def with_profile(thunk):
    """Return the result of a profiled synchronous Scheme call."""
    with profile():
        return thunk()
