"""Compare pinned main, lexical selection and guarded graphs in separate processes."""

import asyncio
import json
import os
import platform
import runpy
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "benchmarks/workloads"
NAMES = ("fib", "mutual", "selftail", "callbacks", "mapfold", "mandelbrot")


def worker(kind):
    from ocotillo.lang.module import Compiler

    data = {}
    for name in NAMES:
        compiler = Compiler()
        compiler.bootstrap()
        compiler.run("(import (srfi 290))")
        source = (WORK / f"{name}.scm").read_text()
        expected = runpy.run_path(str(WORK / f"{name}.py"))["EXPECTED"]
        if kind == "main":
            compiler.run(source)
        elif kind == "lexical":
            from experiments.compiled_cps import compile_compiled
            compile_compiled(compiler, source)
        else:
            from experiments.effects import compile_graph
            compile_graph(compiler, source)
        fn = compiler.env["run"]
        assert fn() == expected
        samples = []
        for _ in range(3):
            start = time.perf_counter_ns()
            result = fn()
            samples.append((time.perf_counter_ns() - start) / 1e6)
            assert result == expected
        data[name] = samples
    return data


async def parameters():
    from experiments.benchmark_persistent_cps import measure
    from experiments.compiled_cps import run_task
    from experiments.context_parameters import ContextParameter
    from experiments.effects import compile_graph
    from experiments.persistent_cps import run
    from experiments.selective_cps import new_compiler
    from ocotillo.runtime.control_runtime import Parameter

    results = {}
    for count in (1, 16, 64):
        variants = {}
        for context in (True, False):
            c = new_compiler()
            bindings = [((ContextParameter if context else Parameter)(0), i + 1)
                        for i in range(count)]
            c.env["p"] = bindings[-1][0]
            r = compile_graph(c, "(define (entry) (await (async (p))))", cooperative_spawn=True)

            async def invoke(c=c, r=r, bindings=bindings, context=context):
                if not context:
                    return await run_task(r, c.env["entry"], bindings=bindings)
                tokens = []
                try:
                    for p, value in bindings:
                        tokens.append((p.binding, p.binding.set(value)))
                    return await run(r, c.env["entry"])
                finally:
                    for var, token in reversed(tokens):
                        var.reset(token)

            variants["context" if context else "bindings"] = invoke
        results[count] = await measure(variants, count, count=500, scale=1000)
    return results


def compare(baseline):
    result = {name: {} for name in NAMES}
    order = ["main", "lexical", "graph"]
    for trial in range(3):
        for kind in order[trial:] + order[:trial]:
            cwd = baseline if kind == "main" else ROOT
            env = dict(os.environ, PYTHONPATH=str(cwd))
            output = subprocess.check_output([sys.executable, str(Path(__file__).resolve()),
                                              "--worker", kind], cwd=cwd, env=env)
            for name, values in json.loads(output).items():
                result[name].setdefault(kind, []).extend(values)
            print(trial, kind, file=sys.stderr)
    for row in result.values():
        for kind, values in row.items():
            row[kind] = {"median": statistics.median(values), "samples": values}
    return {"baseline": subprocess.check_output(["git", "rev-parse", "HEAD"],
                                               cwd=baseline, text=True).strip(),
            "python": platform.python_version(), "machine": platform.machine(),
            "ms": result, "task_us": asyncio.run(parameters())}


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        print(json.dumps(worker(sys.argv[2])))
    else:
        print(json.dumps(compare(Path(sys.argv[1]).resolve()), indent=2))
