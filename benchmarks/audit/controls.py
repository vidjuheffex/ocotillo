"""Repeat the repository's longer CPS comparisons with GC enabled."""

from benchmarks.shared_cps.compilation import compare as compile_comparison
from benchmarks.shared_cps.mapfold import compare as runtime_comparison


if __name__ == "__main__":
    for workload in ("fib", "selftail", "sieve", "closures", "callbacks", "mapfold", "callcc"):
        runtime_comparison(blocks=120, workload=workload, gc_modes=(True,))
    raise SystemExit(bool(compile_comparison(96)))
