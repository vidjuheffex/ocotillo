"""Time the checked-in Scheme workloads on main and the installed candidate."""

import asyncio
import json
import os
import platform
import runpy
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "benchmarks/workloads"


async def roundtrips():
    """Compare the public async macro with the same SRFI registration on both."""
    from ocotillo import names
    from ocotillo.lang.module import Compiler

    c = Compiler()
    c.run("""
      (import (scheme base) (srfi 290))
      (define (plus-one f) (+ 1 (await f)))
      (define (single) (async 42))
      (define (nested) (async (plus-one (async 41))))
    """)
    loop = asyncio.get_running_loop()
    register = c.env[names.munge("future-on-ready!")]
    touch = c.env["touch"]
    data = {}
    for name in ("single", "nested"):
        launch = c.env[name]

        async def once():
            signal = loop.create_future()
            future = launch()
            withdraw = register(future, lambda f: loop.call_soon_threadsafe(signal.set_result, f))
            try:
                result = touch(await signal, 0)
                if result != 42:
                    raise ValueError(result)
            finally:
                withdraw()

        await once()
        samples = []
        for _ in range(3):
            start = time.perf_counter_ns()
            for _ in range(100):
                await once()
            samples.append((time.perf_counter_ns() - start) / 1e8)
        data["async-" + name] = None, samples
    return data


def worker(kind):
    import ocotillo
    from ocotillo.lang.module import Compiler

    assert Path(ocotillo.__file__).resolve().parent == Path.cwd() / "ocotillo"
    sys.setrecursionlimit(100000)
    data = {}
    probes = {
        ROOT / "benchmarks/cooperative/lazy-calls.scm": 20000 * 20001 // 2,
        ROOT / "benchmarks/cooperative/recursive-calls.scm": 5000 * 12 * 13 // 2,
    }
    for path in [*sorted(WORK.glob("*.py")), *probes]:
        name = path.stem
        compiler = Compiler()
        compiler.bootstrap()
        compiler.run("(import (srfi 290))")
        setup = path.with_suffix(".ocotillo.scm")
        if setup.exists():
            compiler.run(setup.read_text())
        source = path.with_suffix(".scm").read_text()
        expected = probes[path] if path in probes else runpy.run_path(str(path))["EXPECTED"]
        start = time.perf_counter_ns()
        compiler.run(source)
        load = (time.perf_counter_ns() - start) / 1e6
        fn = compiler.env["run"]
        first = fn()
        if first != expected:
            raise ValueError((kind, name, "warmup"))
        samples = []
        for _ in range(3):
            start = time.perf_counter_ns()
            result = fn()
            samples.append((time.perf_counter_ns() - start) / 1e6)
            if result != expected:
                raise ValueError((kind, name, result, expected))
        data[name] = load, samples
    data.update(asyncio.run(roundtrips()))
    return data


def compare(main):
    roots = {"main": main, "candidate": ROOT}
    result = {}
    order = list(roots)
    with tempfile.TemporaryDirectory() as cache:
        for trial in range(6):
            for kind in order[::(-1 if trial % 2 else 1)]:
                cwd = roots[kind]
                env = dict(os.environ, PYTHONPATH=str(cwd),
                           OCOTILLO_BUILD_DIR=str(Path(cache) / kind))
                output = subprocess.check_output(
                    [sys.executable, str(Path(__file__).resolve()), "--worker", kind],
                    cwd=cwd, env=env,
                )
                for name, (load, samples) in json.loads(output).items():
                    row = result.setdefault(name, {}).setdefault(
                        kind, {"load_ms": [], "samples": []}
                    )
                    if load is not None:
                        row["load_ms"].append(load)
                    row["samples"].extend(samples)
                print(trial, kind, file=sys.stderr)
    for variants in result.values():
        for row in variants.values():
            row["median"] = statistics.median(row["samples"])
    return {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "trees": {kind: subprocess.check_output(
            ["git", "rev-parse", "HEAD^{tree}"], cwd=cwd, text=True,
        ).strip() for kind, cwd in roots.items()},
        "ms": result,
    }


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        print(json.dumps(worker(sys.argv[2])))
    else:
        print(json.dumps(compare(*(Path(arg).resolve() for arg in sys.argv[1:])), indent=2))
