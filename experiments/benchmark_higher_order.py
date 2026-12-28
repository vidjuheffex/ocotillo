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


def worker(kind):
    import ocotillo
    from ocotillo.lang.module import Compiler

    assert Path(ocotillo.__file__).resolve().parent == Path.cwd() / "ocotillo"
    if kind != "main":
        from experiments.effects import compile_graph
    sys.setrecursionlimit(100000)
    data = {}
    for path in sorted(WORK.glob("*.py")):
        name = path.stem
        compiler = Compiler()
        compiler.bootstrap()
        compiler.run("(import (srfi 290))")
        setup = path.with_suffix(".ocotillo.scm")
        if setup.exists():
            compiler.run(setup.read_text())
        source = path.with_suffix(".scm").read_text()
        expected = runpy.run_path(str(path))["EXPECTED"]
        start = time.perf_counter_ns()
        if kind == "main":
            compiler.run(source)
            route = "stock"
        else:
            runtime = compile_graph(compiler, source)
            route = runtime.routes["run"]
        load = (time.perf_counter_ns() - start) / 1e6
        fn = compiler.env["run"]
        if fn() != expected:
            raise ValueError((kind, name, "warmup"))
        counts = {}
        if kind == "candidate":
            counts = {"loop_entries": runtime.loop_entries, "loop_exits": runtime.loop_exits}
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
