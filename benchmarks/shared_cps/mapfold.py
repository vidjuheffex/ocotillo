"""Control for order, GC and baseline variance in direct workloads."""

import gc
import platform
import runpy
from random import Random
from statistics import median, quantiles
from time import perf_counter_ns, process_time_ns
from types import FunctionType

from benchmarks.shared_cps.compare import CAPTURE, WORK, compile_module, direct

PAIRS = (("control", 0, 1), ("alone", 0, 2), ("mixed", 3, 4))


def procedures(source):
    envs = []
    for build, extra in ((direct, ""), (direct, ""), (compile_module, ""),
                         (direct, CAPTURE), (compile_module, CAPTURE)):
        env, routes = build(source + extra)
        if routes != ({"capture"} if extra and build is compile_module else set()):
            raise AssertionError(routes)
        envs.append(env)
    # A trampoline's own code equality says nothing about its wrapped body.
    for key, fn in envs[0].items():
        if not isinstance(fn, FunctionType) or getattr(fn, "_scheme_raw", fn).__globals__ is not envs[0]:
            continue
        functions = [env[key] for env in envs]
        for raw in (False, True):
            codes = [getattr(f, "_scheme_raw", f).__code__ if raw else f.__code__
                     for f in functions]
            if any(code != codes[0] for code in codes):
                raise AssertionError((key, raw))
    return [env["run"] for env in envs]


def measure(fn, expected):
    wall = perf_counter_ns()
    cpu = process_time_ns()
    value = fn()
    cpu = process_time_ns() - cpu
    wall = perf_counter_ns() - wall
    if value != expected:
        raise AssertionError(value)
    return wall, cpu


def compare(blocks=40, *, workload="mapfold", gc_modes=(True, False)):
    print("workload", workload, "blocks", blocks)
    source = (WORK / f"{workload}.scm").read_text()
    expected = runpy.run_path(str(WORK / f"{workload}.py"))["EXPECTED"]
    rng = Random(184)
    functions = procedures(source)
    order = list(range(len(functions)))
    for _ in range(4):
        for fn in functions:
            measure(fn, expected)
    # Mirror each permutation to balance drift within the block. Pair both
    # clocks on precisely the same work. GC-off is diagnostic only.
    initially_enabled = gc.isenabled()
    for enabled in gc_modes:
        gc.collect()
        if enabled:
            gc.enable()
        else:
            gc.disable()
        samples = [[] for _ in functions]
        collections = [0] * len(functions)
        try:
            for _ in range(blocks):
                rng.shuffle(order)
                totals = [[0, 0] for _ in functions]
                for i in order + order[::-1]:
                    before = sum(g["collections"] for g in gc.get_stats())
                    wall, cpu = measure(functions[i], expected)
                    collections[i] += sum(g["collections"] for g in gc.get_stats()) - before
                    totals[i][0] += wall
                    totals[i][1] += cpu
                for i in order:
                    samples[i].append(totals[i])
        finally:
            if initially_enabled:
                gc.enable()
            else:
                gc.disable()
        print("gc", enabled, "collections", *collections)
        for name, a, b in PAIRS:
            for j, clock in enumerate(("wall", "cpu")):
                ratios = [y[j] / x[j] for x, y in zip(samples[a], samples[b], strict=True)]
                low, _, high = quantiles(ratios, n=4, method="inclusive")
                print(name, clock, "median", round(median(ratios), 4),
                      "quartiles", round(low, 4), round(high, 4), flush=True)


if __name__ == "__main__":
    print(platform.python_version(), platform.machine())
    compare()
