"""CPU time for compiled Scheme division and exact conversion."""

import argparse
from fractions import Fraction
from pathlib import Path
import platform
from statistics import median
import sys
from time import process_time


SOURCE = """
(import (scheme base))
(define (divide-loop n a b)
  (do ((i 0 (+ i 1)) (result 0 (/ a b)))
      ((= i n) result)))
(define (exact-loop n x)
  (do ((i 0 (+ i 1)) (result 0 (exact x)))
      ((= i n) result)))
(define (chart-loop n origin step)
  (do ((i 0 (+ i 1))
       (checksum 0 (+ checksum
                      (exact (floor (/ (- (* i 0.25) origin) step))))))
      ((= i n) checksum)))
"""


def measure(procedure, arguments, expected, trials):
    def check(result):
        assert result == expected, (result, expected)
        expected_type = type(expected)
        if expected_type is Fraction:
            assert isinstance(result, Fraction)
        else:
            assert type(result) is expected_type
    check(procedure(*arguments))
    samples = []
    for _ in range(trials):
        start = process_time()
        result = procedure(*arguments)
        samples.append((process_time() - start) * 1000)
        check(result)
    return median(samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--size", type=int, default=300000)
    parser.add_argument("--trials", type=int, default=7)
    args = parser.parse_args()
    if args.size < 1 or args.trials < 1:
        parser.error("size and trials must be positive")
    checkout = args.checkout.resolve()
    sys.path.insert(0, str(checkout))
    import ocotillo
    from ocotillo.lang.module import Compiler

    module_path = Path(ocotillo.__file__).resolve()
    if not module_path.is_relative_to(checkout):
        parser.error(f"Ocotillo imported from unexpected location: {module_path}")
    print(f"Ocotillo {ocotillo.__version__}: {module_path}")
    print(f"Python {platform.python_version()}; {args.size:,} iterations, "
          f"median of {args.trials} CPU-time trials (ms)")
    compiler = Compiler({"__name__": "compiled_numeric_benchmark"})
    compiler.run(SOURCE)
    n = args.size
    env = compiler.env
    cases = (
        ("Float / float", "divide__loop", (n, 7.5, 3.0), 2.5),
        ("Float / int", "divide__loop", (n, 7.5, 3), 2.5),
        ("Int / float", "divide__loop", (n, 5, 2.0), 2.5),
        ("Int / int", "divide__loop", (n, 6, 3), 2),
        ("Exact quotient", "divide__loop", (n, 7, 3), Fraction(7, 3)),
        ("Exact integral float", "exact__loop", (n, -257.0), -257),
        ("Exact fractional float", "exact__loop", (n, 3.125), Fraction(25, 8)),
        ("Exact integer", "exact__loop", (n, -257), -257),
        ("Chart lookup", "chart__loop", (n, 100.0, 4.0), sum(i // 16 - 25 for i in range(n))),
    )
    for label, operation, arguments, expected in cases:
        timing = measure(env[operation], arguments, expected, args.trials)
        print(f"{label:<24} {timing:10.2f}", flush=True)


if __name__ == "__main__":
    main()
