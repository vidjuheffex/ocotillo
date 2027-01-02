"""Run with python -m benchmarks.mixed_revisions from the checkout."""

import gc
import statistics
import tracemalloc
import weakref
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from ocotillo.embedding import Session

SLOT = """
(define-syntax define-slot
  (syntax-rules ()
    ((_ name initial)
     (begin
       (define storage (vector initial))
       (define-syntax name
         (identifier-syntax
           (_ (vector-ref storage 0))
           ((set! _ value) (vector-set! storage 0 value))))))))
"""


def source(step, extra=""):
    """Build one complete mixed library revision."""
    return f"""
    (define-library (mixed)
      (import (scheme base) (srfi 211 identifier-syntax) (srfi 69) (only builtins dict))
      (export app shot run tick! count items cache gesture gesture? left)
      (begin
        {SLOT}
        (define-slot app #f)
        (define-slot shot #f)
        (define-record-type <gesture> (gesture x) gesture? (x left))
        (define items (vector 1))
        (define cache (make-hash-table))
        (define count 0)
        (define handle (dict))
        (set! app handle)
        (define (tick!) (set! count (+ count 1)) count)
        (define (run) (+ count {step}))
        {extra}))
    """


def storage(module):
    """Inspect generated globals, including obsolete slot vectors."""
    return {k: v for k, v in vars(module).items()
            if k.startswith("_Z_syntax_rules_") and k.endswith("_storage")}


def measure(root, mode):
    """Track weak survivors and time compiler iteration separately from exec."""
    from ocotillo.lang.module import Compiler
    from ocotillo.lang.syntax import ENVIRONMENT

    path = root / "mixed.sld"
    path.write_text(source(0))
    session = Session(library_path=[root])
    session.load(source="(import (scheme base) (mixed) (ocotillo reload))")
    selective = mode == "selective"
    if selective:
        session.eval("(prepare-procedures! '(mixed))")
    registry = session._registry
    saved = session["run"]
    groups = [weakref.WeakSet() for _ in range(4)]
    original = Compiler._compile

    def timed(compiler, *args, **kwargs):
        nonlocal elapsed
        units = original(compiler, *args, **kwargs)
        sentinel = object()
        while True:
            start = perf_counter()
            unit = next(units, sentinel)
            if compiler.env.get("__name__") == "mixed":
                elapsed += perf_counter() - start
            if unit is sentinel:
                return
            yield unit

    def track(session, registry):
        module = registry.modules["mixed"]
        for group, obj in zip(groups, (session["run"], module, vars(module)[ENVIRONMENT],
                                       type(session["gesture"](0)))):
            group.add(obj)

    def report(label):
        gc.collect()
        print(label, [len(g) for g in groups],
              round(tracemalloc.get_traced_memory()[0] / 1024), "KiB", flush=True)

    def counts():
        slots = storage(registry.modules["mixed"])
        return len(slots), len({id(v[0]) for v in slots.values() if isinstance(v[0], dict)})

    print(mode)
    print("edits median-ms expansion-ms (slots, handles) records edges")
    print("weak survivors [functions, modules, environments, record types] traced memory")
    tracemalloc.start()
    with patch.object(Compiler, "_compile", timed):
        for batch in range(3):
            times, compile_times = [], []
            for index in range(1, 101):
                n = batch * 100 + index
                track(session, registry)
                path.write_text(source(n))
                elapsed = 0
                start = perf_counter()
                if mode == "replay":
                    session.reload()
                elif selective:
                    session.eval("(revise-procedures! '(mixed))")
                else:
                    session.eval("(reload-library! '(mixed))")
                times.append(1000 * (perf_counter() - start))
                compile_times.append(1000 * elapsed)
                if session["run"]() != n or saved() != 0:
                    raise AssertionError(n)
            # Selective expansion bypasses the full-library compiler iterator.
            print(n, round(statistics.median(times), 2),
                  "-" if selective else round(statistics.median(compile_times), 2),
                  counts(), len(registry.records),
                  sum(len(r.imports) for r in registry.records.values()))
            report("tracked")
        for _ in range(10):
            path.write_text(source(-1, "" if selective else '(error "reject")'))
            try:
                if mode == "replay":
                    session.reload()
                elif selective:
                    session.eval("""(call-with-reload-transaction (lambda ()
                        (revise-procedures! '(mixed)) (error "reject")))""")
                else:
                    session.eval("(reload-library! '(mixed))")
            except Exception as error:
                if "reject" not in str(error):
                    raise
            else:
                raise AssertionError("accepted broken revision")
        print("after failures", session["run"](), counts())
        report("rollback")
    del saved
    report("released")
    registry = session = None
    report("shutdown")
    tracemalloc.stop()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        for mode in ("selective", "in-place", "replay"):
            measure(Path(directory), mode)
