"""Check cooperative turns, embedding calls, compiler phases and reload retention."""

import cProfile
import gc
import json
import pstats
import sys
import tracemalloc
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns

from ocotillo import Session, libraries
from ocotillo.runtime import cooperative
from ocotillo.runtime.reload import runtime_bindings
from ocotillo.runtime.srfi18_runtime import make_mutex


def time_call(fn, expected, count=1000):
    """Median CPU nanoseconds per invocation after two warmup batches."""
    samples = []
    for _ in range(13):
        start = process_time_ns()
        for _ in range(count):
            value = fn()
        elapsed = process_time_ns() - start
        assert value == expected
        samples.append(elapsed / count)
    return round(median(samples[2:]))


def _session(persistent):
    """Retain a direct-emitter control for comparisons with older snapshots."""
    if persistent:
        return Session()
    session = Session(import_base=False)
    if not hasattr(session._compiler, "_evaluate_direct"):
        return Session(persistent=False)
    session._compiler.evaluate_source = session._compiler._evaluate_direct
    session.eval("(import (scheme base))")
    return session


def turns(persistent):
    """Separate the direct host call from one-shot execution and future suspension."""
    s = _session(persistent)
    s["host"] = lambda x: x + 1
    s.eval("""(import (srfi 290) (only (ocotillo future core) make-pending-future))
        (define (leaf x) (+ x 1))
        (define (callback x) (host x))
        (define (waiter f) (+ 1 (await f)))""")
    leaf, callback, waiter = (s[name] for name in ("leaf", "callback", "waiter"))
    make = s["make-pending-future"]
    machine = cooperative.Machine
    timings = {"host_to_scheme": time_call(lambda: leaf(41), 42, 50000),
               "host_to_scheme_to_host": time_call(lambda: callback(41), 42, 50000),
               "machine_leaf": time_call(lambda: machine(leaf, 41).advance().value, 42)}
    parks, resumes = [], []
    for _ in range(501):
        state = cooperative._Outcome()
        job = make(False, make_mutex(), True, state.wait, state.callbacks.register)
        start = process_time_ns()
        parked = machine(waiter, job).advance()
        parks.append(process_time_ns() - start)
        state.publish(lambda: 41)
        start = process_time_ns()
        done = parked.resume()
        resumes.append(process_time_ns() - start)
        assert done.value == 42
    timings.update(first_park=parks[0], park=median(parks[1:]), resume=median(resumes[1:]))
    return timings


def retention(root):
    """Change names each edit, retaining every 50th procedure until the final sweep."""
    source = """(define-library (sample) (import (scheme base) (srfi 290))
      (export read-tag) (begin (define (read-tag) 'tag{})))"""
    (root / "sample.sld").write_text(source.format(0))
    session = Session(library_path=[root])
    session.eval("""(import (ocotillo reload) (sample))
      (define (update text) (reload-library-from-string! '(sample) text))""")
    update = session["update"]
    module = session._registry.modules["sample"]
    kept, checkpoints = {}, {}
    for i in range(20):
        update(source.format(i))
    gc.collect()
    tracemalloc.start()
    for i in range(1, 504):
        update(source.format(i))
        if i % 50 == 0:
            kept[i] = session["read-tag"]
        if i in (50, 100, 250, 500, 503):
            gc.collect()
            size, peak = tracemalloc.get_traced_memory()
            checkpoints[i] = dict(live_bytes=size, peak_bytes=peak,
                                  helpers=len(runtime_bindings(module)), held=len(kept))
            assert all(str(fn()) == f"tag{k}" for k, fn in kept.items())
            if i == 500:
                kept.clear()
    tracemalloc.stop()
    checkpoints["reload_ns"] = time_call(lambda: update(source.format(999)), None, 10)
    return checkpoints


def profile(persistent):
    """Attribute exclusive CPU time to compiler stages for a mixed module."""
    source = "(define saved #f) (define (take) (call/cc (lambda (k) (set! saved k) 1)))"
    source += "".join(f"(define (f{i} x) (if (> x 1) (* x x) (+ x 1)))" for i in range(200))
    session = _session(persistent)
    session.eval(source)
    profiler = cProfile.Profile(timer=process_time_ns, timeunit=1e-9)
    profiler.runcall(session.eval, source)
    assert session["f199"](6) == 36
    stats = pstats.Stats(profiler)
    by_file = {}
    for (path, _, name), (_, _, own, _, _) in stats.stats.items():
        key = Path(path).name if path != "~" else name
        by_file[key] = by_file.get(key, 0) + own
    return {key: round(100 * value / stats.total_tt, 2)
            for key, value in sorted(by_file.items(), key=lambda pair: -pair[1]) if value >= stats.total_tt * .01}


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        root = Path(directory)
        libraries.configure(build_dir=root / "cache")
        data = {"python": sys.version.split()[0], "retention": retention(root)}
        for flag in (True, False):
            data["default" if flag else "escape"] = dict(turn_ns=turns(flag), compile_pct=profile(flag))
        print(json.dumps(data, indent=2))
