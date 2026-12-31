"""Compare repeated source edits with fixed and unique symbol spellings."""

import gc
import json
import sys
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import Session
from ocotillo.runtime import symbols
from ocotillo.runtime.reload import runtime_bindings


def measure(root, unique):
    """Trace live allocations after collection without holding old procedures."""
    source = """(define-library (sample) (import (scheme base) (srfi 290))
      (export read-tag) (begin (define (read-tag) (cons 'tag{} {}))))"""
    (root / "sample.sld").write_text(source.format(0, 0))
    session = Session(library_path=[root])
    session.eval("""(import (ocotillo reload) (sample))
      (define (update text) (reload-library-from-string! '(sample) text))""")
    update = session["update"]
    module = session._registry.modules["sample"]
    previous = len(symbols._table)
    checkpoints = {}
    gc.collect()
    tracemalloc.start()
    for i in range(1, 2001):
        update(source.format(i if unique else 0, i))
        if i in (100, 500, 1000, 2000):
            gc.collect()
            current, peak = tracemalloc.get_traced_memory()
            value = session["read-tag"]()
            assert value.cdr == i and str(value.car) == f"tag{i if unique else 0}"
            checkpoints[i] = dict(live=current, peak=peak, symbols=len(symbols._table) - previous,
                                  helpers=len(runtime_bindings(module)))
    tracemalloc.stop()
    return checkpoints


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        print(json.dumps(measure(Path(directory), sys.argv[1] == "unique"), indent=2))
