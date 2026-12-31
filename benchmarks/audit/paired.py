"""Alternate the loop guard with the previous integer-only guard in one process."""

import gc
import json
import runpy
import sys
from pathlib import Path
from statistics import median
from time import thread_time_ns
from unittest.mock import patch

from ocotillo.lang.emit import Emitter
from ocotillo.lang.module import Compiler

WORK = Path(__file__).resolve().parents[1] / "workloads"
guard = Emitter._numeric_guard


def integer_only(self, values, *, allow_float=False):
    """Use the old integer-only test at every site."""
    return guard(self, values, allow_float=False)


def build(source, method):
    """Compile outside the timed sections, without changing the runtime."""
    compiler = Compiler()
    compiler.bootstrap()
    with patch.object(Emitter, "_numeric_guard", method):
        output = compiler.run(source)
    return compiler.env["run"], output


def compare(path):
    """Check all answers and report a paired ratio for each order separately."""
    setup = path.with_suffix(".ocotillo.scm")
    source = (setup.read_text() if setup.exists() else "") + path.with_suffix(".scm").read_text()
    expected = runpy.run_path(str(path))["EXPECTED"]
    a, before = build(source, integer_only)
    b, after = build(source, guard)
    gc.collect()
    ratios = []
    samples = [[], []]
    for i in range(44):
        for j in (i % 2, 1 - i % 2):
            fn = (a, b)[j]
            start = thread_time_ns()
            result = fn()
            elapsed = thread_time_ns() - start
            assert result == expected
            if i >= 4:
                samples[j].append(elapsed / 1e6)
        if i >= 4:
            ratios.append(samples[1][-1] / samples[0][-1])
    return dict(same_output=before == after, previous_ms=median(samples[0]),
                loop_ms=median(samples[1]), ratio=median(ratios),
                previous_first=median(ratios[::2]), loop_first=median(ratios[1::2]))


if __name__ == "__main__":
    sys.setrecursionlimit(100000)
    print(json.dumps({path.stem: compare(path) for path in sorted(WORK.glob("*.py"))}, indent=2))
