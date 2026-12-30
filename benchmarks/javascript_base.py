"""Audit first-class base bindings and measure standalone ES module compilation.

Run this file with PYTHONPATH pointing at the checkout to measure. Use the
same script for both revisions. Unsupported new fixtures are reported as such.
"""

from gzip import compress
from pathlib import Path
from statistics import median
from time import process_time_ns

from ocotillo import JavaScriptCompileError, compile_javascript, libraries, names


FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "javascript"


def audit():
    base = libraries.load(("scheme", "base"))
    supported, missing = [], []
    for name in sorted(map(names.demunge, base.__scheme_exports__)):
        try:
            compile_javascript(f"(import (scheme base)) {name}")
        except JavaScriptCompileError as exc:
            if "binding not supported" not in str(exc):
                raise
            missing.append(name)
        else:
            supported.append(name)
    for title, group in (("available", supported), ("missing", missing)):
        print(title, len(group), *group)


def programs():
    for stem, exports in (
        ("arith", ("count-down", "constant")),
        ("control", ("loop", "save", "resume", "catch")),
        ("ffi", ()),
        ("ffi-dom", ("click-count", "disconnect")),
        ("future-dom", ("wait-for-result", "manual-rejected?", "load-json")),
        ("counter", ()),
        ("conversions", ()),
        ("ports", ()),
        ("rationalize", ()),
        ("standard", ()),
    ):
        path = FIXTURES / (stem + ".scm")
        source = path.read_text(encoding="utf-8")
        if stem == "counter":
            yield "native-counter", source.replace("(number->string count)",
                                                   '((js-global "String") count)'), path, exports
        yield stem, source, path, exports


def measure(samples=96):
    print("fixture bytes gzip_bytes median_compile_ms")
    for name, source, filename, exports in programs():
        def build():
            return compile_javascript(source, filename=filename, exports=exports)

        try:
            code = build().encode()
        except JavaScriptCompileError as exc:
            if name not in ("counter", "conversions", "rationalize") or "binding not supported" not in str(exc):
                raise
            print(name, "unsupported")
            continue
        times = []
        for _ in range(samples):
            start = process_time_ns()
            build()
            times.append(process_time_ns() - start)
        print(name, len(code), len(compress(code, mtime=0)), round(median(times) / 1e6, 4))


if __name__ == "__main__":
    audit()
    measure()
