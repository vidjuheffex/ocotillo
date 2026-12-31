"""Compare CLI cache misses, cache hits and direct Scheme execution in fresh processes."""

import json
import os
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns

WORK = Path(__file__).resolve().parents[1] / "workloads"


def measure():
    """Measure mixed source preparation with libraries already loaded."""
    from ocotillo import Session

    session = Session()
    source = "(define saved #f) (define (take) (call/cc (lambda (k) (set! saved k) 1)))"
    source += "".join(f"(define (f{i} x) (if (> x 1) (* x x) (+ x 1)))" for i in range(200))
    samples = []
    for _ in range(12):
        start = process_time_ns()
        session.eval(source)
        samples.append((process_time_ns() - start) / 1e6)
        assert session["f199"](6) == 36
    return median(samples[2:])


def compare(roots, directory):
    """Alternate source trees, giving each process pair a new Scheme cache."""
    program = directory / "startup.scm"
    program.write_text("(import (scheme base) (scheme write)) (write (+ 1 2))")
    results = {str(root): [] for root in roots}
    for trial in range(10):
        for index, root in enumerate(roots):
            env = dict(os.environ, PYTHONPATH=str(root),
                       OCOTILLO_BUILD_DIR=str(directory / f"cache-{trial}-{index}"))

            def run(*args):
                return subprocess.check_output([sys.executable, *args], cwd=directory, env=env)

            row = {}
            for mode in ("cold", "warm"):
                start = perf_counter_ns()
                output = run("-m", "ocotillo", program)
                assert output == b"3"
                row[mode] = (perf_counter_ns() - start) / 1e6
            row["mixed"] = float(run(__file__))
            row.update(json.loads(run(WORK.parent / "audit/history.py", "default")))
            results[str(root)].append(row)
        roots.reverse()
    for root, rows in results.items():
        print(root, {key: round(median(row[key] for row in rows), 4) for key in rows[0]})


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(measure())
    else:
        with TemporaryDirectory() as tmp:
            compare([Path(arg).resolve() for arg in sys.argv[1:]], Path(tmp))
