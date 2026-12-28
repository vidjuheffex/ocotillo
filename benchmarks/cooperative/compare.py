"""Time the checked-in Scheme workloads on main and the installed candidate."""

import ast
import asyncio
import gc
import hashlib
import json
import os
import platform
import runpy
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "benchmarks/workloads"


async def measure_future(compiler, name, expected, count):
    """Both hosts use the same SRFI record, subscription and final retrieval."""
    from ocotillo import names

    loop = asyncio.get_running_loop()
    register = compiler.env[names.munge("future-on-ready!")]
    touch = compiler.env["touch"]
    launch = compiler.env[name]

    async def once():
        signal = loop.create_future()
        future = launch()
        withdraw = register(future, lambda f: loop.call_soon_threadsafe(signal.set_result, f))
        try:
            result = touch(await signal, 0)
            if result != expected:
                raise ValueError((name, result, expected))
        finally:
            withdraw()

    await once()
    samples = []
    for _ in range(4):
        turn()
        start = time.perf_counter_ns()
        for _ in range(count):
            await once()
        samples.append((time.perf_counter_ns() - start) / (1e6 * count))
    return None, samples, None


def turn():
    # Both processes are pinned to the same core by the caller. Let one
    # run at a time and reverse order after each pair, outside the timer.
    print("ready", flush=True)
    input()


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
        gc.collect()
        turn()
        start = time.perf_counter_ns()
        emitted = compiler.run(source)
        load = (time.perf_counter_ns() - start) / 1e6
        bodies = [ast.dump(n) for n in ast.parse(emitted).body if isinstance(n, ast.FunctionDef)]
        fingerprint = hashlib.sha256(repr(bodies).encode()).hexdigest()
        fn = compiler.env["run"]
        first = fn()
        if first != expected:
            raise ValueError((kind, name, "warmup"))
        samples = []
        for _ in range(4):
            turn()
            start = time.perf_counter_ns()
            result = fn()
            samples.append((time.perf_counter_ns() - start) / 1e6)
            if result != expected:
                raise ValueError((kind, name, result, expected))
        data[name] = load, samples, fingerprint
        if name in ("callbacks", "nqueens", "interop", "selftail", "lazy-calls", "recursive-calls"):
            compiler.run("(define (launch) (async (run)))")
            data["inside-" + name] = asyncio.run(measure_future(compiler, "launch", expected, 1))
    c = Compiler()
    c.run("""
      (import (scheme base) (srfi 290))
      (define (plus-one f) (+ 1 (await f)))
      (define (single) (async 42))
      (define (nested) (async (plus-one (async 41))))
    """)
    for name in ("single", "nested"):
        data["async-" + name] = asyncio.run(measure_future(c, name, 42, 100))
    return data


def compare(main):
    roots = {"main": main, "candidate": ROOT}
    result = {}
    order = list(roots)
    with tempfile.TemporaryDirectory() as cache:
        for trial in range(5):
            with ExitStack() as stack:
                processes = {}
                for kind, cwd in roots.items():
                    env = dict(os.environ, PYTHONPATH=str(cwd), PYTHONHASHSEED="7",
                               OCOTILLO_BUILD_DIR=str(Path(cache) / kind))
                    processes[kind] = stack.enter_context(subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve()), "--worker", kind],
                        cwd=cwd, env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    ))
                lines = {k: proc.stdout.readline() for k, proc in processes.items()}
                i = trial
                while all(line.strip() == "ready" for line in lines.values()):
                    for kind in order[::(-1 if i % 2 else 1)]:
                        proc = processes[kind]
                        print("go", file=proc.stdin, flush=True)
                        lines[kind] = proc.stdout.readline()
                    i += 1
                for kind, line in lines.items():
                    for name, (load, samples, fingerprint) in json.loads(line).items():
                        row = result.setdefault(name, {}).setdefault(
                            kind, {"load_ms": [], "samples": [], "direct_ast": fingerprint}
                        )
                        if row["direct_ast"] != fingerprint:
                            raise ValueError((name, "unstable direct code"))
                        if load is not None:
                            row["load_ms"].append(load)
                        row["samples"].extend(samples)
                print("pair", trial + 1, file=sys.stderr)
    for variants in result.values():
        if variants["main"]["direct_ast"]:
            variants["same_direct_ast"] = variants["main"]["direct_ast"] == variants["candidate"]["direct_ast"]
        for row in (variants["main"], variants["candidate"]):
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
