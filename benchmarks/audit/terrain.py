"""Compare loop guards in separate Scheme registries against the same terrain."""

import gc
import json
import os
import sys
from pathlib import Path
from time import thread_time_ns
from unittest.mock import patch

from benchmarks.audit.paired import guard, integer_only
from ocotillo import Session
from ocotillo.lang.emit import Emitter

TILES = [(0, 0, True), (0, 4, True), (-21, -49, True), (0, 0, False)]


def build(root, method):
    """Compile each variant into an independent empty build directory."""
    directory = root / "game" / ("cache-" + method.__name__)
    directory.mkdir()
    with patch.dict(os.environ, OCOTILLO_BUILD_DIR=str(directory)), \
            patch.object(Emitter, "_numeric_guard", method):
        session = Session(library_path=[root / "game/src", root / "bamboo/src/ocotillo_bamboo/scheme"])
        session.eval("""
          (import (world mesh))
          (define (sample x z near)
            (let* ((packet (car (mesh-job 4242 x z (if near 'detail 'distant) '() '())))
                   (drawing (chunk-drawing packet)))
              (if drawing (car drawing) (chunk-vertices packet))))""")
        return session


def compare(root):
    """Exclude first visits and compare all ground position elements outside the timer."""
    os.chdir(root / "game")
    sessions = [build(root, method) for method in (integer_only, guard)]
    runs = [s["sample"] for s in sessions]
    results = {str(tile): [] for tile in TILES}
    for i in range(11):
        for tile in TILES:
            values, times = [None, None], [0, 0]
            for j in (i % 2, 1 - i % 2):
                gc.collect()
                start = thread_time_ns()
                values[j] = runs[j](*tile)
                times[j] = (thread_time_ns() - start) / 1e6
            assert len(values[0]) > 0 and list(values[0]) == list(values[1])
            if i:
                results[str(tile)].append(times)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    sys.setrecursionlimit(100000)
    compare(Path(sys.argv[1]).resolve())
