"""Compare the three opt-in control backends on identical Scheme workloads."""

import asyncio
import json
import platform
import runpy
import statistics
import sys
import time

from experiments.benchmark_selective_cps import NAMES, WORKLOADS
from experiments.native_coroutines import compile_native
from experiments.persistent_cps import compile_persistent, run as persistent_run
from experiments.selective_cps import (
    Machine, TaskOutcome, compile_selected, future_adapters, make_mutex,
    new_compiler, run as generator_run,
)
from ocotillo import names


async def measure(variants, expected, *, count=1, repeats=5, scale=1e6):
    samples = {name: [] for name in variants}
    items = list(variants.items())
    for fn in variants.values():
        assert await fn() == expected
    for trial in range(repeats):
        offset = trial % len(items)
        for name, fn in items[offset:] + items[:offset]:
            start = time.perf_counter_ns()
            for _ in range(count):
                result = await fn()
                assert result == expected, (name, result, expected)
            samples[name].append((time.perf_counter_ns() - start) / count / scale)
    return {name: {"median": round(statistics.median(values), 4),
                   "samples": [round(v, 4) for v in values]}
            for name, values in samples.items()}


def setup(kind, source, *, mixed=False):
    c = new_compiler()
    if mixed:
        c.run(source)
        source = "(define (entry) (run))"
    if kind == "direct":
        c.run(source)

        async def invoke(*args):
            return c.env["run"](*args)
    elif kind == "generator":
        compile_selected(c, source)
        adapters = future_adapters(c)

        async def invoke(*args):
            return await generator_run(Machine(c.env["entry" if mixed else "run"],
                                               *args, adapters=adapters))
    elif kind == "persistent":
        runtime = compile_persistent(c, source)

        async def invoke(*args):
            return await persistent_run(runtime, c.env["entry" if mixed else "run"], *args)
    elif kind == "native":
        runtime = compile_native(c, source)

        async def invoke(*args):
            return await runtime.invoke(c.env["entry" if mixed else "run"], *args)
    else:
        raise ValueError(kind)
    return c, invoke


def prepare_workloads():
    prepared = {}
    for name in NAMES:
        source = (WORKLOADS / f"{name}.scm").read_text()
        expected = runpy.run_path(str(WORKLOADS / f"{name}.py"))["EXPECTED"]
        variants = {kind: setup(kind, source)[1]
                    for kind in ("direct", "generator", "persistent", "native")}
        variants.update({f"{kind}_mixed": setup(kind, source, mixed=True)[1]
                         for kind in ("generator", "persistent", "native")})
        prepared[name] = (variants, expected)
    return prepared


async def workloads(prepared):
    report = {}
    for name, (variants, expected) in prepared.items():
        report[name] = await measure(variants, expected)
        print(f"Measured {name}", file=sys.stderr)
    return report


async def scheduling():
    source = "(define (helper f) (+ 1 (await f))) (define (run f) (helper f))"
    variants = {}
    loop = asyncio.get_running_loop()
    for kind in ("generator", "persistent", "native"):
        c, invoke = setup(kind, source)
        c.run("(import (prefix (only (ocotillo future core) make-pending-future) cps:))")
        make_pending = c.env[names.munge("cps:make-pending-future")]

        async def wait(invoke=invoke, make_pending=make_pending):
            outcome = TaskOutcome()
            future = make_pending(False, make_mutex(), True, outcome.wait,
                                  outcome.callbacks.register)
            loop.call_soon(outcome.publish, lambda: 41)
            return await invoke(future)

        variants[kind] = wait

    async def raw_asyncio():
        future = loop.create_future()
        loop.call_soon(future.set_result, 41)
        return 1 + await future

    variants["raw_asyncio_reference"] = raw_asyncio
    return await measure(variants, 42, count=1000, scale=1000)


async def main(prepared):
    return {"python": platform.python_version(), "machine": platform.machine(),
            "workload_ms": await workloads(prepared), "pending_wait_us": await scheduling()}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main(prepare_workloads())), indent=2))
