"""Run from checkout with python -m benchmarks.shared_cps.compare."""

import platform
import runpy
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import Entry, compile_module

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


RECURSIVE_CAPTURE = """
(define saved #f)
(define visits 0)
(define (walk n)
  (set! visits (+ visits 1))
  (if (= n 0)
      (call/cc (lambda (k) (set! saved k) 1))
      (+ n (walk (- n 1)))))
"""


def compare_frames():
    """Alternate persistent implementations. Stock cannot resume after return."""
    for depth in (12, 100):
        envs = [compile_module(RECURSIVE_CAPTURE, compact=flag)[0] for flag in (False, True)]
        total = depth * (depth + 1) // 2
        for env in envs:
            if env["walk"](depth) != total + 1:
                raise AssertionError("bad capture")
        for key, argument in (("walk", depth), ("saved", 7)):
            calls = 200
            samples = [[], []]
            for i in range(26):
                for j in (i % 2, 1 - i % 2):
                    env = envs[j]
                    fn, visits = env[key], env["visits"]
                    start = perf_counter_ns()
                    for _ in range(calls):
                        value = fn(argument)
                    elapsed = perf_counter_ns() - start
                    if value != total + (1 if key == "walk" else argument):
                        raise AssertionError("bad result")
                    if env["visits"] - visits != (calls * (depth + 1) if key == "walk" else 0):
                        raise AssertionError("unexpected replay")
                    if i >= 2:
                        samples[j].append(elapsed / calls)
            ratio = statistics.median(b / a for a, b in zip(*samples, strict=True))
            print(key, depth, *(round(statistics.median(xs), 1) for xs in samples), round(ratio, 4))


def direct(source):
    c = Compiler()
    c.bootstrap()
    c.run(source, persistent=False)
    return c.env, frozenset()


def persistent(source):
    c = Compiler()
    c.bootstrap()
    c.evaluate_source(source, "<bench>")
    return c.env, {name for name, value in c.env.items() if isinstance(value, Entry)}


def measure(source, expected, routes, *, regions=True, public=False):
    build, run = [[], []], [[], []]
    functions = [None, None]
    for i in range(6):
        for j in (i % 2, 1 - i % 2):
            start = perf_counter_ns()
            if not j:
                env, selected = direct(source)
            elif public:
                env, selected = persistent(source)
            else:
                env, selected = compile_module(source, regions=regions)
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
            a, b, c, d, ratio = measure(source + extra, expected, routes, public=True)
            print(group, name, *(round(x, 4) for x in (a, b, ratio, c, d)), flush=True)
    a, b, c, d, ratio = measure(COLD, 39000, {"left", "right", "run"}, public=True)
    print("cold recursive", *(round(x, 4) for x in (a, b, ratio, c, d)))
    a, b, c, d, ratio = measure(COLD, 39000, {"left", "right", "run"}, regions=False)
    print("forced recursive", *(round(x, 4) for x in (a, b, ratio, c, d)))
    env, _ = persistent(CAPTURE)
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
    print("phase depth ordinary_cps_ns compact_cps_ns paired_ratio")
    compare_frames()
    env, _ = persistent(Path(__file__).with_name("dynamic.scm").read_text())
    if env["run"]() != 7:
        raise AssertionError("dynamic capture")
    resume = env["saved"]
    times = []
    for _ in range(9):
        start = perf_counter_ns()
        for _ in range(1000):
            value = resume(1)
        times.append((perf_counter_ns() - start) / 1000)
        if value != 7 or env["p"]() != 0:
            raise AssertionError("dynamic restoration")
    print("dynamic_resume_ns", statistics.median(times))


if __name__ == "__main__":
    main()
