"""Paired cost of preparing the same Scheme text for immediate use or Python output."""

from statistics import median
from time import process_time_ns

from benchmarks.shared_cps.compare import CAPTURE, WORK, Compiler


def measure(source, emit, selective):
    compiler = Compiler()
    compiler.bootstrap()
    start = process_time_ns()
    if emit:
        run = compiler.run if selective else compiler._run_direct
    else:
        run = compiler.evaluate_source if selective else compiler._evaluate_direct
    run(source, "<bench>")
    elapsed = process_time_ns() - start
    assert callable(compiler.env["run"])
    return elapsed / 1e6


def compare(blocks=32):
    print("mode group workload direct_ms selective_ms paired_delta_ms budget_ms status")
    misses = 0
    for emit in (False, True):
        for mixed in (False, True):
            for name in ("fib", "selftail", "sieve", "closures", "callbacks", "mapfold", "callcc"):
                source = (WORK / f"{name}.scm").read_text() + (CAPTURE if mixed else "")
                samples = []
                for i in range(blocks + 4):
                    first = bool(i % 2)
                    a = measure(source, emit, first)
                    b = measure(source, emit, not first)
                    if i >= 4:
                        samples.append((b, a) if first else (a, b))
                stock, selected = map(median, zip(*samples))
                delta = median(b - a for a, b in samples)
                budget = max(0.5, stock * 0.2) + int(mixed)
                misses += delta > budget
                print("emit" if emit else "source", "mixed" if mixed else "alone", name,
                      *(round(v, 4) for v in (stock, selected, delta, budget)),
                      "MISS" if delta > budget else "ok", flush=True)
    return misses


if __name__ == "__main__":
    raise SystemExit(bool(compare()))
