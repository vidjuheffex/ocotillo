"""Measure generated blocks, conservative direct selection and previous backends."""

import asyncio
import json
import platform
import runpy
import sys

from experiments.benchmark_persistent_cps import NAMES, WORKLOADS, measure, setup
from experiments.compiled_cps import compile_compiled, run_task
from experiments.persistent_cps import run
from experiments.selective_cps import TaskOutcome, make_mutex, new_compiler
from ocotillo import names


def setup_compiled(source, *, selective=True, cooperative_spawn=False):
    c = new_compiler()
    r = compile_compiled(c, source, selective=selective, cooperative_spawn=cooperative_spawn)

    async def invoke(*args):
        if cooperative_spawn:
            return await run_task(r, c.env["run"], *args)
        return await run(r, c.env["run"], *args)

    return c, r, invoke


def prepare():
    prepared = {}
    routes = {}
    for name in NAMES:
        source = (WORKLOADS / f"{name}.scm").read_text()
        expected = runpy.run_path(str(WORKLOADS / f"{name}.py"))["EXPECTED"]
        variants = {kind: setup(kind, source)[1] for kind in ("direct", "persistent", "native")}
        for kind, selective in (("compiled", False), ("selective", True)):
            _, r, variants[kind] = setup_compiled(source, selective=selective)
            if selective:
                routes[name] = r.routes
        prepared[name] = variants, expected
    return prepared, routes


async def scheduling():
    source = "(define (helper f) (+ 1 (await f))) (define (run f) (helper f))"
    variants = {}
    loop = asyncio.get_running_loop()
    for kind in ("persistent", "native", "compiled", "selective"):
        if kind in ("compiled", "selective"):
            c, _, invoke = setup_compiled(source, selective=kind == "selective")
        else:
            c, invoke = setup(kind, source)
        c.run("(import (prefix (only (ocotillo future core) make-pending-future) cps:))")
        make_pending = c.env[names.munge("cps:make-pending-future")]

        async def wait(invoke=invoke, make_pending=make_pending):
            outcome = TaskOutcome()
            f = make_pending(False, make_mutex(), True, outcome.wait, outcome.callbacks.register)
            loop.call_soon(outcome.publish, lambda: 41)
            return await invoke(f)

        variants[kind] = wait
    return await measure(variants, 42, count=1000, scale=1000)


async def cooperative():
    _, _, compiled = setup_compiled("(define (run) (+ 1 (await (async 41))))", cooperative_spawn=True)

    async def child():
        return 41

    async def native():
        return 1 + await asyncio.create_task(child())

    return await measure({"compiled_srfi": compiled, "raw_asyncio_reference": native},
                         42, count=1000, scale=1000)


async def mixed_reactive():
    # One real pending SRFI future around an ordinary arithmetic loop.
    # The direct reference uses the same result but a pre-published future,
    # since stock synchronous touch cannot wait on the owner's event loop.
    source = """
      (define (compute n)
        (let loop ((i n) (total 0))
          (if (= i 0) total (loop (- i 1) (+ total i)))))
      (define (run f) (+ (compute 300000) (await f)))
    """
    loop = asyncio.get_running_loop()
    variants = {}
    for kind in ("direct_ready_reference", "native", "compiled", "selective"):
        if kind in ("compiled", "selective"):
            c, _, invoke = setup_compiled(source, selective=kind == "selective")
        else:
            c, invoke = setup("direct" if kind == "direct_ready_reference" else kind, source)
        c.run("(import (prefix (only (ocotillo future core) make-pending-future) cps:))")
        make_pending = c.env[names.munge("cps:make-pending-future")]

        async def wait(invoke=invoke, make_pending=make_pending, kind=kind):
            outcome = TaskOutcome()
            f = make_pending(False, make_mutex(), True, outcome.wait, outcome.callbacks.register)
            if kind == "direct_ready_reference":
                outcome.publish(lambda: 42)
            else:
                loop.call_soon(outcome.publish, lambda: 42)
            return await invoke(f)

        variants[kind] = wait
    return await measure(variants, 45000150042)


async def main(prepared, routes):
    results = {}
    for name, (variants, expected) in prepared.items():
        results[name] = await measure(variants, expected)
        print(f"Measured {name}", file=sys.stderr)
    return {"python": platform.python_version(), "machine": platform.machine(),
            "workload_ms": results, "selection": routes,
            "pending_wait_us": await scheduling(), "cooperative_task_us": await cooperative(),
            "mixed_reactive_ms": await mixed_reactive()}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main(*prepare())), indent=2))
