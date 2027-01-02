"""Measure small file edits and retention with python -m benchmarks.revisions."""

import gc
import platform
import statistics
import tracemalloc
import weakref
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from ocotillo.embedding import Session


def measure(path, replay):
    """Compare early and late batches with one retained host registration."""
    def edit(value):
        path.write_text(f"""
          (define-library (sample) (import (scheme base)) (export read-value)
            (begin (define (read-value) {value})))
        """)

    edit(0)
    session = Session(library_path=[path.parent])
    session.load(source="(import (sample) (ocotillo reload))")
    saved = session["read-value"]
    handlers = [lambda: session["read-value"]()]
    old = weakref.WeakSet()
    tracemalloc.start()
    for batch in range(5):
        timings = []
        for index in range(100):
            value = 100 * batch + index + 1
            old.add(session["read-value"])
            edit(value)
            start = perf_counter()
            if replay:
                session.reload()
            else:
                session.eval("(reload-library! '(sample))")
            timings.append(1000 * (perf_counter() - start))
            if handlers[0]() != value or saved() != 0:
                raise AssertionError(value)
        gc.collect()
        live = tracemalloc.get_traced_memory()[0]
        print("session" if replay else "in-place", value,
              f"{statistics.median(timings):.2f} ms", len(old), f"{live / 1024:.0f} KiB")
    tracemalloc.stop()


if __name__ == "__main__":
    print(platform.python_version(), platform.system(), platform.machine())
    with TemporaryDirectory() as directory:
        for replay in (False, True):
            measure(Path(directory) / "sample.sld", replay)
            gc.collect()
