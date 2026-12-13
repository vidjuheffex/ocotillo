"""Measure source-only LSP analysis of a real project document.

Use the Python environment that contains the project's dependencies.
The game/application is never launched. Report measured work by analysis
operation and the most expensive Scheme libraries, alongside elapsed time
and the serialized snapshot size. This is a diagnostic benchmark, not an
editor timeout override.

    python benchmarks/measure_lsp.py /path/to/project/src/main.sld
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from ocotillo.lang.analysis import DEFAULT_SOURCE_CHAR_LIMIT, DEFAULT_WORK_LIMIT, ProjectAnalysis
from ocotillo.lsp.worker import index_snapshot


class MeasuredAnalysis(ProjectAnalysis):
    def __init__(self, path, **kwargs):
        self.operations = Counter()
        self.files = Counter()
        self.active_file = str(path)
        super().__init__(path, **kwargs)

    def step(self, count=1):
        caller = sys._getframe(1).f_code
        self.operations[f"{Path(caller.co_filename).name}:{caller.co_name}"] += count
        self.files[self.active_file] += count
        super().step(count)

    def run_forms(self, env, path, forms, positions):
        previous = self.active_file
        self.active_file = str(path)
        try:
            return super().run_forms(env, path, forms, positions)
        finally:
            self.active_file = previous


def measure(path, limit, source_char_limit=DEFAULT_SOURCE_CHAR_LIMIT):
    start = time.perf_counter()
    project = MeasuredAnalysis(path, work_limit=limit, source_char_limit=source_char_limit)
    analysis_seconds = time.perf_counter() - start
    start = time.perf_counter()
    snapshot = index_snapshot(project)
    encoded = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    snapshot_seconds = time.perf_counter() - start
    diagnostics = project.diagnostics
    result = {
        "file": str(path),
        "work_limit": limit,
        "work_used": sum(project.operations.values()),
        "analysis_seconds": round(analysis_seconds, 3),
        "snapshot_seconds": round(snapshot_seconds, 3),
        "snapshot_bytes": len(encoded),
        "source_files": len(project.sources),
        "source_char_limit": source_char_limit,
        "source_chars": source_char_limit - project.remaining_source_chars,
        "entry_occurrences": len(snapshot["occurrences"]),
        "complete": project.complete,
        "diagnostic_counts": dict(Counter(item["code"] for item in diagnostics)),
        "analysis_limits": [item["message"] for item in diagnostics
                            if item["code"] == "analysis-limit"],
        "operations": dict(project.operations.most_common()),
        "largest_files": project.files.most_common(15),
        "last_entry_line": max(
            (item["range"]["end"]["line"] + 1 for item in snapshot["occurrences"]),
            default=0,
        ),
    }
    print("LSP_WORK " + json.dumps(result, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--work-limit", type=int, action="append")
    parser.add_argument("--source-char-limit", type=int, default=DEFAULT_SOURCE_CHAR_LIMIT)
    args = parser.parse_args()
    if args.source_char_limit <= 0:
        parser.error("source character limit must be positive")
    path = args.file.resolve(strict=True)
    for limit in args.work_limit or [DEFAULT_WORK_LIMIT]:
        if limit <= 0:
            parser.error("work limit must be positive")
        measure(path, limit, args.source_char_limit)


if __name__ == "__main__":
    main()
