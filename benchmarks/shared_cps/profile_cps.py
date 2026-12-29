"""Separate call counts from uninstrumented timings on one checkout."""

import cProfile
import platform
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from benchmarks.shared_cps.compare import COLD, compile_module, direct

DYNAMIC = Path(__file__).with_name("dynamic.scm").read_text()

NESTED = """
(define saved #f)
(define hits 0)
(define (tick) (set! hits (+ hits 1)))
(define (walk n)
  (if (= n 0)
      (call/cc (lambda (k) (set! saved k) 1))
      (dynamic-wind tick (lambda () (walk (- n 1))) tick)))
"""


def timings(fn, args, expected, calls):
    samples = []
    for i in range(26):
        start = perf_counter_ns()
        for _ in range(calls):
            result = fn(*args)
        elapsed = perf_counter_ns() - start
        if result != expected:
            raise AssertionError(result)
        if i >= 2:
            samples.append(elapsed / calls)
    return round(median(samples) / 1000, 3)


def profile(name, fn, args, count):
    profiler = cProfile.Profile()
    profiler.enable()
    for _ in range(count):
        fn(*args)
    profiler.disable()
    # pstats keys collide for separately emitted functions called f0 on
    # line one. Sum raw entries before grouping to preserve all procedures.
    calls = Counter()
    seconds = Counter()
    for row in profiler.getstats():
        if isinstance(row.code, str):
            if row.code.startswith("<method 'disable'"):
                continue
            key = row.code
        else:
            key = f"{Path(row.code.co_filename).name}:{row.code.co_name}"
        calls[key] += row.callcount
        seconds[key] += row.inlinetime
    print(name, "calls per operation", calls.total() / count)
    print("calls  self %  function")
    for key, duration in seconds.most_common(15):
        print(f"{calls[key] / count:5.1f} {100 * duration / seconds.total():6.1f}  {key}")


def main():
    print(platform.python_version(), platform.machine(), "median microseconds")
    stock = direct(COLD)[0]["run"]
    forced = compile_module(COLD, regions=False)[0]["run"]
    env = compile_module(DYNAMIC)[0]
    if env["run"]() != 7:
        raise AssertionError("dynamic capture")
    resume = env["saved"]
    print("stock", timings(stock, (), 39000, 20))
    print("forced", timings(forced, (), 39000, 5))
    print("dynamic", timings(resume, (1,), 7, 500))
    if env["p"]() != 0:
        raise AssertionError("leaked binding")
    for depth in (8, 64, 256):
        nested = compile_module(NESTED)[0]
        if nested["walk"](depth) != 1:
            raise AssertionError("nested capture")
        calls = max(1, 256 // depth)
        print("winds", depth, timings(nested["saved"], (9,), 9, calls))
        if nested["hits"] != 2 * depth * (1 + 26 * calls):
            raise AssertionError("missing or repeated wind hook")
    profile("forced", forced, (), 30)
    profile("dynamic", resume, (1,), 2000)


if __name__ == "__main__":
    main()
