"""CPU time for compiled vector loops with calculated operands."""

import argparse
from pathlib import Path
import platform
from statistics import median
import sys
from time import process_time


def measure(procedure, arguments, check, trials):
    check(procedure(*arguments))
    samples = []
    for _ in range(trials):
        start = process_time()
        result = procedure(*arguments)
        samples.append((process_time() - start) * 1000)
        check(result)
    return median(samples)


def exercise(compiler, tag, size, trials):
    name = "vector" if tag == "vector" else "f64vector"
    if tag != "vector":
        compiler.run("(import (srfi 160 f64))")
    compiler.run(f"""
        (define (read-direct v n)
          (do ((i 0 (+ i 1)) (sum 0.0 (+ sum ({name}-ref v i))))
              ((= i n) sum)))
        (define (read-offset v base n)
          (do ((i 0 (+ i 1)) (sum 0.0 (+ sum ({name}-ref v (+ base i)))))
              ((= i n) sum)))
        (define (write-computed v n x)
          (do ((i 0 (+ i 1))) ((= i n) v)
            ({name}-set! v i (+ x 1.0))))
        (define (blend-row lattice blended base width v)
          (do ((i 0 (+ i 1))) ((= i width) blended)
            (let ((a ({name}-ref lattice (+ base i))))
              ({name}-set! blended i
                (+ a (* (- ({name}-ref lattice (+ base i width)) a) v))))))
    """)
    if tag != "vector":
        from ocotillo.runtime.srfi160_runtime import from_elements

        def make_vector(values):
            return from_elements(tag, values)
    else:
        make_vector = list

    row = [float(i % 17) for i in range(size)]
    source = make_vector([0.0] * 3 + row + [x + 2.0 for x in row])
    result = make_vector([0.0] * size)
    direct = make_vector(row)
    expected = [x + 0.5 for x in row]
    env = compiler.env

    def check_sum(value):
        assert value == sum(row)

    def check_write(value):
        assert value is result and all(x == 3.0 for x in value)

    def check_blend(value):
        assert value is result and list(value) == expected

    cases = (
        ("Direct read", "read__direct", (direct, size), check_sum),
        ("Offset read", "read__offset", (source, 3, size), check_sum),
        ("Computed write", "write__computed", (result, size, 2.0), check_write),
        ("Blend row", "blend__row", (source, result, 3, size, 0.25), check_blend),
    )
    for label, operation, arguments, check in cases:
        timing = measure(env[operation], arguments, check, trials)
        print(f"{tag:<8} {label:<20} {timing:10.2f}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--types", nargs="+", choices=("vector", "f64"), default=["vector", "f64"])
    parser.add_argument("--size", type=int, default=200000)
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
    compiler = Compiler({"__name__": "computed_vector_benchmark"})
    compiler.run("(import (scheme base))")
    for tag in args.types:
        exercise(compiler, tag, args.size, args.trials)


if __name__ == "__main__":
    main()
