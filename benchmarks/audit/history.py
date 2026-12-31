"""Compare CLI startup and warm loop execution across isolated source snapshots."""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

WORK = Path(__file__).resolve().parents[1] / "workloads"
ROOT = WORK.parents[1]
REFS = ["v0.15.14", "b3b3ea0", "67adcba", "v0.16.7", "6094b6b"]


def loops(mode):
    """Time repeated, checked calls without source loading in the timer."""
    from ocotillo.lang.module import Compiler

    sys.setrecursionlimit(100_000)
    results = {}
    for name in ("mandelbrot", "callbacks", "callcc", "interop", "fib", "lists", "closures"):
        compiler = Compiler()
        compiler.bootstrap()
        setup = WORK / f"{name}.ocotillo.scm"
        source = (setup.read_text() if setup.exists() else "") + (WORK / f"{name}.scm").read_text()
        compiler.run(source, **({"persistent": False} if mode == "escape" else {}))
        expected = runpy.run_path(str(WORK / f"{name}.py"))["EXPECTED"]
        run = compiler.env["run"]
        samples = []
        for i in range(17):
            start = process_time_ns()
            result = run()
            elapsed = process_time_ns() - start
            assert result == expected
            if i >= 2:
                samples.append(elapsed / 1e6)
        results[name] = median(samples)
    print(json.dumps(results))


def compare(root):
    """Rotate variants and isolate disk caches. A warm CLI still starts a fresh process."""
    program = root / "start.scm"
    program.write_text("(import (scheme base) (scheme write)) (write (+ 1 2))")
    variants = [(ref, mode) for ref in REFS for mode in ("default", "escape")
                if ref != REFS[0] or mode == "default"]
    results = {f"{ref}/{mode}": [] for ref, mode in variants}
    for ref in REFS:
        folder = root / ref
        folder.mkdir()
        archive = subprocess.check_output(["git", "archive", ref, "ocotillo"], cwd=ROOT)
        subprocess.run(["tar", "-xf", "-"], input=archive, cwd=folder, check=True)
    for trial in range(5):
        for ref, mode in variants:
            env = dict(os.environ, PYTHONPATH=str(root / ref),
                       OCOTILLO_BUILD_DIR=str(root / f"{ref}-{mode}-{trial}"))
            command = [sys.executable, "-m", "ocotillo"]
            if mode == "escape":
                command.append("--escape-only")
            times = []
            for _ in range(2):
                start = perf_counter_ns()
                answer = subprocess.check_output([*command, program], cwd=root, env=env)
                times.append((perf_counter_ns() - start) / 1e6)
                assert answer.strip() == b"3"
            data = subprocess.check_output([sys.executable, __file__, mode], cwd=root, env=env)
            results[f"{ref}/{mode}"].append(dict(cold=times[0], warm=times[1], **json.loads(data)))
        variants = variants[4:] + variants[:4]
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        loops(sys.argv[1])
    else:
        with TemporaryDirectory() as directory:
            compare(Path(directory))
