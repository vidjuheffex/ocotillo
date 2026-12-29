"""Run from checkout with python -m benchmarks.shared_cps.compare."""

import platform
import runpy
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import compile_module

WORK = Path(__file__).resolve().parents[1] / "workloads"
CAPTURE = """
(define saved #f)
(define (capture)
  (let ((x 0))
    (let ((n (call/cc (lambda (k) (set! saved k) 1))))
      (set! x (+ x n)) x)))
"""


COLD = """(define saved #f)
(define (left n)
  (if (< n 0) (call/cc (lambda (k) (set! saved k) 1))
      (if (= n 0) 0 (+ n (right (- n 1))))))
(define (right n)
  (if (= n 0) 0 (+ n (left (- n 1)))))
(define (run)
  (let loop ((i 0) (sum 0))
    (if (= i 500) sum
        (loop (+ i 1) (+ sum (left 12))))))"""


def direct(source):
    c = Compiler()
    c.bootstrap()
    c.run(source)
    return c.env, frozenset()


def measure(source, expected, routes, *, regions=True):
    build, run = [[], []], [[], []]
    functions = [None, None]
    for i in range(6):
        for j in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            env, selected = compile_module(source, regions=regions) if j else direct(source)
            elapsed = perf_counter_ns() - start
            if j and selected != routes:
                raise AssertionError(selected)
            functions[j] = env["run"]
            if j and source == COLD and (functions[j].direct is not None) != regions:
                raise AssertionError("unexpected guarded route")
            if i:
                build[j].append(elapsed)
    for i in range(28):
        for j in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            value = functions[j]()
            elapsed = perf_counter_ns() - start
            if value != expected:
                raise AssertionError("result mismatch")
            if i >= 4:
                run[j].append(elapsed)
    medians = [statistics.median(xs) / 1e6 for xs in run + build]
    ratio = statistics.median(b / a for a, b in zip(*run, strict=True))
    return *medians, ratio


def main():
    sys.setrecursionlimit(10000)
    print(platform.python_version(), platform.machine())
    print("group workload stock_ms selected_ms paired_ratio stock_load_ms selected_load_ms")
    for name in ("fib", "selftail", "sieve", "closures", "callbacks", "mapfold", "callcc"):
        source = (WORK / f"{name}.scm").read_text()
        expected = runpy.run_path(str(WORK / f"{name}.py"))["EXPECTED"]
        for group, extra, routes in (("alone", "", set()), ("mixed", CAPTURE, {"capture"})):
            a, b, c, d, ratio = measure(source + extra, expected, routes)
            print(group, name, *(round(x, 4) for x in (a, b, ratio, c, d)), flush=True)
    a, b, c, d, ratio = measure(COLD, 39000, {"left", "right", "run"})
    print("cold recursive", *(round(x, 4) for x in (a, b, ratio, c, d)))
    a, b, c, d, ratio = measure(COLD, 39000, {"left", "right", "run"}, regions=False)
    print("forced recursive", *(round(x, 4) for x in (a, b, ratio, c, d)))
    env, _ = compile_module(CAPTURE)
    saved = env["capture"]()
    if saved != 1:
        raise AssertionError(saved)
    resume = env["saved"]
    times = []
    for i in range(9):
        start = perf_counter_ns()
        for _ in range(5000):
            value = resume(1)
        times.append((perf_counter_ns() - start) / 5000)
        if value != 1 + (i + 1) * 5000:
            raise AssertionError(value)
    print("resume_ns", statistics.median(times))


if __name__ == "__main__":
    main()
