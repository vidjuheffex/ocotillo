"""Measure selected compilation overhead separately from unchanged main.

Run with python -m experiments.benchmark_selective_cps from the checkout.
Run benchmarks/compare_compiler.py --baseline CHECKOUT for the main/branch
comparison. The experiment intentionally disables some normal optimizations.
"""

import asyncio
import json
import platform
import runpy
import statistics
import time
from pathlib import Path

from experiments.selective_cps import (
    Done, Machine, compile_selected, future_adapters, new_compiler, run,
)
from ocotillo.lang.module import Compiler

WORKLOADS = Path(__file__).resolve().parents[1] / "benchmarks" / "workloads"
NAMES = ("fib", "mutual", "selftail", "callbacks", "mapfold", "mandelbrot")


def measure_variants(variants, expected, repeats=7):
    samples = {name: [] for name in variants}
    items = list(variants.items())
    for trial in range(repeats):
        offset = trial % len(items)
        for name, fn in items[offset:] + items[:offset]:
            start = time.perf_counter_ns()
            result = fn()
            elapsed = time.perf_counter_ns() - start
            if result != expected:
                raise AssertionError((name, result, expected))
            samples[name].append(elapsed)
    return {name: round(statistics.median(times) / 1e6, 4)
            for name, times in samples.items()}


def workload(name):
    sources = [WORKLOADS / f"{name}.ocotillo.scm", WORKLOADS / f"{name}.scm"]
    sources = [path.read_text() for path in sources if path.is_file()]
    normal = Compiler()
    normal.bootstrap()
    debug = Compiler(source_locations=True)
    debug.bootstrap()
    selected = new_compiler()
    mixed = new_compiler()
    adapters = future_adapters(selected)
    mixed_adapters = future_adapters(mixed)
    for source in sources:
        normal.run(source)
        debug.run(source)
        compile_selected(selected, source)
        mixed.run(source)
    compile_selected(mixed, "(define (cooperative-entry) (run))")

    def cooperative():
        result = Machine(selected.env["run"], adapters=adapters).advance()
        if not isinstance(result, Done):
            raise AssertionError("pure benchmark unexpectedly parked")
        return result.value

    def mixed_entry():
        result = Machine(mixed.env["cooperative__entry"], adapters=mixed_adapters).advance()
        assert isinstance(result, Done)
        return result.value

    expected = runpy.run_path(str(WORKLOADS / f"{name}.py"))["EXPECTED"]
    variants = {"normal": normal.env["run"], "debug": debug.env["run"],
                "selected": cooperative, "mixed": mixed_entry}
    for fn in variants.values():
        assert fn() == expected
    return measure_variants(variants, expected)


async def scheduling():
    c = new_compiler()
    compile_selected(c, "(define (run) (await (async 42)))")
    adapters = future_adapters(c, cooperative_spawn=True)

    async def raw():
        return 42

    async def native():
        return await asyncio.create_task(raw())

    async def selected():
        return await run(Machine(c.env["run"], adapters=adapters))

    async def batch(fn, count):
        start = time.perf_counter_ns()
        for _ in range(count):
            assert await fn() == 42
        return (time.perf_counter_ns() - start) / count / 1000

    samples = {"asyncio_us": [], "selected_us": []}
    for trial in range(7):
        order = [(native, "asyncio_us"), (selected, "selected_us")]
        if trial % 2:
            order.reverse()
        for fn, label in order:
            samples[label].append(await batch(fn, 1000))
    return {name: round(statistics.median(values), 2) for name, values in samples.items()}


if __name__ == "__main__":
    report = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "workload_ms": {name: workload(name) for name in NAMES},
        "task_create_and_await": asyncio.run(scheduling()),
    }
    print(json.dumps(report, indent=2))
