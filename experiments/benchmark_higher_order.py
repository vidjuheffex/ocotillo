"""Time the checked-in Scheme workloads on main and two generations of the selector."""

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

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "benchmarks/workloads"


def warmup(fn, kind, runtime):
    """Count persistent frame constructions only during the untimed warmup."""
    if kind == "main":
        return fn(), {}
    from experiments import persistent_cps as vm

    original = vm.Frame
    frames = 0

    def count(*args):
        nonlocal frames
        frames += 1
        return original(*args)

    entries, exits = runtime.loop_entries, runtime.loop_exits
    vm.Frame = count
    try:
        result = fn()
    finally:
        vm.Frame = original
    return result, {"frames": frames, "loop_entries": runtime.loop_entries - entries,
                    "loop_exits": runtime.loop_exits - exits}


def worker(kind):
    import ocotillo
    from ocotillo.lang.module import Compiler

    assert Path(ocotillo.__file__).resolve().parent == Path.cwd() / "ocotillo"
    if kind != "main":
        from experiments.effects import compile_graph
    sys.setrecursionlimit(100000)
    data = {}
    probes = {
        ROOT / "experiments/lazy-calls.scm": 20000 * 20001 // 2,
        ROOT / "experiments/recursive-calls.scm": 5000 * 12 * 13 // 2,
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
        runtime = None
        start = time.perf_counter_ns()
        if kind == "main":
            compiler.run(source)
            route = "stock"
        else:
            runtime = compile_graph(compiler, source)
            route = runtime.routes["run"]
        load = (time.perf_counter_ns() - start) / 1e6
        fn = compiler.env["run"]
        first, counts = warmup(fn, kind, runtime)
        if first != expected:
            raise ValueError((kind, name, "warmup"))
        samples = []
        for _ in range(3):
            start = time.perf_counter_ns()
            result = fn()
            samples.append((time.perf_counter_ns() - start) / 1e6)
            if result != expected:
                raise ValueError((kind, name, result, expected))
        data[name] = route, load, samples, counts
    return data


def compare(main, previous):
    roots = {"main": main, "previous": previous, "candidate": ROOT}
    result = {}
    order = list(roots)
    with tempfile.TemporaryDirectory() as cache:
        for trial in range(3):
            for kind in order[trial:] + order[:trial]:
                cwd = roots[kind]
                env = dict(os.environ, PYTHONPATH=str(cwd),
                           OCOTILLO_BUILD_DIR=str(Path(cache) / kind))
                output = subprocess.check_output(
                    [sys.executable, str(Path(__file__).resolve()), "--worker", kind],
                    cwd=cwd, env=env,
                )
                for name, (route, load, samples, counts) in json.loads(output).items():
                    row = result.setdefault(name, {}).setdefault(
                        kind, {**counts, "route": route, "load_ms": [], "samples": []}
                    )
                    if any(row[field] != value for field, value in counts.items()):
                        raise ValueError((name, kind, "inconsistent warmup counts"))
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
        ).strip() for kind, cwd in roots.items() if kind != "candidate"},
        "ms": result,
    }


if __name__ == "__main__":
    if sys.argv[1] == "--worker":
        print(json.dumps(worker(sys.argv[2])))
    else:
        print(json.dumps(compare(*(Path(arg).resolve() for arg in sys.argv[1:])), indent=2))
