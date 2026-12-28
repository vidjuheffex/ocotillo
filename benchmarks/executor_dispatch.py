"""Compare two checkouts using the same Python, Scheme workloads and dependencies.

Run: uv run --locked python benchmarks/executor_dispatch.py ../executor-base
"""

import gc
import json
import os
import platform
import statistics
import subprocess
import sys
import threading
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = """
(import (scheme base) (ocotillo executors) (srfi 290) (only time sleep))
(define (serial n)
  (call-with-executor (make-bounded-executor 1 0)
    (lambda (pool)
      (let loop ((i n) (total 0))
        (if (zero? i) total
            (loop (- i 1) (+ total (await (executor-submit! pool (lambda () 1))))))))))
(define (burst n delay)
  (call-with-executor (make-bounded-executor 4)
    (lambda (pool)
      (let loop ((i n) (jobs '()))
        (if (zero? i) (apply + (await-all jobs))
            (loop (- i 1)
              (cons (executor-submit! pool
                      (lambda () (when delay (sleep delay)) 1)) jobs)))))))
"""


def sample():
    import ocotillo
    from ocotillo.lang.module import Compiler
    from ocotillo.runtime import executors
    from ocotillo.runtime.srfi18_runtime import thread_join_bang

    assert Path(ocotillo.__file__).resolve().parent == Path.cwd() / "ocotillo"
    compiler = Compiler()
    compiler.run(SOURCE)
    serial, burst = compiler.env["serial"], compiler.env["burst"]
    result = {}
    for name, fn, args in [
        ("serial", serial, (500,)),
        ("burst", burst, (500, False)),
        ("sleep_1ms", burst, (200, 0.001)),
    ]:
        fn(8, *args[1:])
        gc.collect()
        start = time.perf_counter_ns()
        value = fn(*args)
        result[name + "_us_per_job"] = (time.perf_counter_ns() - start) / 1000 / args[0]
        if value != args[0]:
            raise AssertionError((name, value))

    # Force early registrations: late observers would execute inline.
    observed = threading.Semaphore(0)
    ready = threading.Event()
    pool = executors.Executor(1, False)
    start = time.perf_counter_ns()
    executors.submit(pool, lambda: ready.wait(30), lambda job: job, 0)
    try:
        for _ in range(500):
            job = executors.submit(pool, lambda: 1, lambda job: job, 0)
            job.ready_callbacks.register(observed.release)
    finally:
        executors.shutdown(pool)
        ready.set()
    for _ in range(500):
        if not observed.acquire(timeout=30):
            raise TimeoutError("missing notification")
    result["observed_runtime_us_per_job"] = (time.perf_counter_ns() - start) / 500_000

    # Keep the sole slot occupied so the backlog is identical on both builds.
    gate = threading.Event()
    pool = executors.Executor(1, False)

    def submit(run):
        return executors.submit(pool, run, lambda job: job, 0)

    first = submit(lambda: gate.wait(30))
    try:
        gc.collect()
        tracemalloc.start()
        jobs = [submit(threading.current_thread) for _ in range(500)]
        result["queued_KiB"] = tracemalloc.get_traced_memory()[0] / 1024
        tracemalloc.stop()
    finally:
        executors.shutdown(pool)
        gate.set()
    if not thread_join_bang(first, 30):
        raise TimeoutError("gate expired")
    result["native_threads_for_500"] = len({thread_join_bang(job, 30) for job in jobs})
    print(json.dumps(result))


def compare(base):
    paths = {"main": base.resolve(), "candidate": ROOT}
    results = {key: [] for key in paths}
    for trial in range(5):
        for key in (reversed(paths) if trial % 2 else paths):
            path = paths[key]
            out = subprocess.check_output(
                [sys.executable, str(Path(__file__).resolve()), "--sample"],
                cwd=path, env=dict(os.environ, PYTHONPATH=str(path)), text=True,
            )
            results[key].append(json.loads(out))
    print(platform.python_version(), platform.platform())
    for metric in results["main"][0]:
        for key, samples in results.items():
            values = [s[metric] for s in samples]
            print(metric, key, round(statistics.median(values), 2), [round(v, 2) for v in values])


if __name__ == "__main__":
    if sys.argv[1:] == ["--sample"]:
        sample()
    else:
        compare(Path(sys.argv[1]))
