"""CPU time for native vector accesses with statically proven scalar guards."""

import argparse
from pathlib import Path
import platform
import sys

from compiled_vector_operands import measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--size", type=int, default=200000)
    parser.add_argument("--trials", type=int, default=7)
    args = parser.parse_args()
    if args.size < 1 or args.trials < 1:
        parser.error("size and trials must be positive")
    checkout = args.checkout.resolve()
    sys.path.insert(0, str(checkout))
    import ocotillo
    from ocotillo.lang.module import Compiler
    from ocotillo.runtime.srfi160_runtime import from_elements

    if not Path(ocotillo.__file__).resolve().is_relative_to(checkout):
        parser.error(f"Ocotillo imported from unexpected location: {ocotillo.__file__}")
    print(f"Ocotillo {ocotillo.__version__}: {ocotillo.__file__}")
    print(f"Python {platform.python_version()}; {args.size:,} iterations, "
          f"median of {args.trials} CPU-time trials (ms)")
    compiler = Compiler({"__name__": "guard_benchmark"})
    compiler.run("""
      (import (scheme base) (srfi 160 f64) (srfi 160 u32))
      (define (direct v n)
        (do ((i 0 (+ i 1)) (sum 0.0 (+ sum (f64vector-ref v i))))
            ((= i n) sum)))
      (define (affine v n)
        (do ((i 0 (+ i 1)) (sum 0.0 (+ sum (f64vector-ref v (+ (* i 2) 1)))))
            ((= i n) sum)))
      (define (ordinary v n)
        (do ((i 0 (+ i 1)) (sum 0.0 (+ sum (vector-ref v (+ (* i 2) 1)))))
            ((= i n) sum)))
      (define (float-fill v n)
        (do ((i 0 (+ i 1))) ((= i n) v) (f64vector-set! v i 3.0)))
      (define (float-ramp v n)
        (do ((i 0 (+ i 1))) ((= i n) v) (f64vector-set! v i (+ i 0.5))))
      (define (integer-fill v n)
        (do ((i 0 (+ i 1))) ((= i n) v) (u32vector-set! v i 42)))
      (define (integer-calc v n)
        (do ((i 0 (+ i 1))) ((= i n) v) (u32vector-set! v i (+ 20 (* 2 3)))))
      (define (dynamic-fill v n x)
        (do ((i 0 (+ i 1))) ((= i n) v) (u32vector-set! v i x)))
    """)
    n = args.size
    row = [float(i % 17) for i in range(n)]
    source = [x for value in row for x in (0.0, value)]
    packed = from_elements("f64", source)
    direct = from_elements("f64", row)
    floating = from_elements("f64", [0.0] * n)
    integer = from_elements("u32", [0] * n)
    expected_sum = sum(row)
    ramp = [i + 0.5 for i in range(n)]

    def check_sum(value):
        assert value == expected_sum

    def check_elements(vector, expected):
        def check(value):
            assert value is vector and list(value) == expected
        return check

    cases = (
        ("f64 direct read (control)", "direct", (direct, n), check_sum),
        ("f64 affine read", "affine", (packed, n), check_sum),
        ("vector affine read", "ordinary", (source, n), check_sum),
        ("f64 literal write", "float__fill", (floating, n), check_elements(floating, [3.0] * n)),
        ("f64 computed ramp", "float__ramp", (floating, n), check_elements(floating, ramp)),
        ("u32 literal write", "integer__fill", (integer, n), check_elements(integer, [42] * n)),
        ("u32 computed write", "integer__calc", (integer, n), check_elements(integer, [26] * n)),
        ("u32 dynamic write (control)", "dynamic__fill", (integer, n, 42), check_elements(integer, [42] * n)),
    )
    for label, name, arguments, check in cases:
        timing = measure(compiler.env[name], arguments, check, args.trials)
        print(f"{label:<30} {timing:10.2f}", flush=True)


if __name__ == "__main__":
    main()
