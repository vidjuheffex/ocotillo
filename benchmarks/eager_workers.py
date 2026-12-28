"""Measure desktop SRFI 290 jobs on two checkouts with the same interpreter.

uv run --locked python benchmarks/eager_workers.py ../eager-base
"""

import gc
import os
import platform
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = """
(import (scheme base) (srfi 290) (only time sleep))
(define (simple) (async 1))
(define (nested) (async (await (async 1))))
(define (blocking) (async (sleep 0.001) 1))
(define (serial submit n)
  (let loop ((i n) (total 0))
    (if (zero? i) total
        (loop (- i 1) (+ total (await (submit)))))))
(define (burst submit n)
  (let loop ((i n) (total 0))
    (if (zero? i) total
        (let ((jobs (map (lambda (_) (submit)) '(1 2 3 4 5 6 7 8))))
          (loop (- i 8) (+ total (apply + (await-all jobs))))))))
"""
CASES = [
    ("serial", "simple", 500),
    ("serial", "nested", 200),
    ("serial", "blocking", 100),
    ("burst", "blocking", 200),
]


def sample():
    import ocotillo
    from ocotillo.lang.module import Compiler

    assert Path(ocotillo.__file__).resolve().parent == Path.cwd() / "ocotillo"
    compiler = Compiler()
    compiler.run(PROGRAM)
    results = []
    for mode, kind, count in CASES:
        run, submit = compiler.env[mode], compiler.env[kind]
        run(submit, 8)
        gc.collect()
        start = time.perf_counter_ns()
        total = run(submit, count)
        results.append((time.perf_counter_ns() - start) / (1000 * count))
        if total != count:
            raise AssertionError((mode, kind, total))

    # Count actual starts separately so instrumentation cannot affect timings.
    starts = 0
    original = threading.Thread.start

    def count_start(thread):
        nonlocal starts
        starts += 1
        return original(thread)

    with patch.object(threading.Thread, "start", count_start):
        compiler.env["serial"](compiler.env["simple"], 500)
    print(*results, starts)


def compare(base):
    paths = {"main": base.resolve(), "candidate": ROOT}
    results = {name: [] for name in paths}
    for trial in range(5):
        for name in (reversed(paths) if trial % 2 else paths):
            path = paths[name]
            output = subprocess.check_output(
                [sys.executable, str(Path(__file__).resolve()), "--sample"],
                cwd=path, env=dict(os.environ, PYTHONPATH=str(path)), text=True,
            )
            results[name].append([float(item) for item in output.split()])
    print(platform.python_version(), platform.platform())
    labels = [f"{mode}/{kind} us/job" for mode, kind, _ in CASES]
    for i, label in enumerate([*labels, "additional starts for 500 warm jobs"]):
        for name, trials in results.items():
            values = [trial[i] for trial in trials]
            print(label, name, round(statistics.median(values), 2), [round(v, 2) for v in values])


if __name__ == "__main__":
    if sys.argv[1:] == ["--sample"]:
        sample()
    else:
        compare(Path(sys.argv[1]))
