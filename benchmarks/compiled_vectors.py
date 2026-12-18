"""CPU time for compiled Scheme scalar vector loops (not Python callbacks)."""

import argparse
from pathlib import Path
import platform
from statistics import median
import sys
from time import process_time


TYPES = {
    "vector": ("make-vector", "1"),
    "u8": ("make-u8vector", "1"),
    "u32": ("make-u32vector", "1"),
    "f64": ("make-f64vector", "1.0"),
    "c128": ("make-c128vector", "1.0+2.0i"),
}


def measure(procedure, arguments, expected, trials):
    assert procedure(*arguments) == expected
    samples = []
    for _ in range(trials):
        start = process_time()
        result = procedure(*arguments)
        samples.append((process_time() - start) * 1000)
        assert result == expected
    return median(samples)


def exercise(compiler, tag, size, trials):
    constructor, sample = TYPES[tag]
    name = "vector" if tag == "vector" else f"{tag}vector"
    if tag != "vector":
        compiler.run(f"(import (srfi 160 {tag}))")
    compiler.run(f"""
        (define (read-sum v n)
          (let loop ((i 0) (sum 0))
            (if (= i n) sum (loop (+ i 1) (+ sum ({name}-ref v i))))))
        (define (literal-sum v n)
          (let loop ((i 0) (sum 0))
            (if (= i n) sum (loop (+ i 1) (+ sum ({name}-ref v 0))))))
        (define (write-all v n x)
          (let loop ((i 0))
            (if (= i n) i
                (begin ({name}-set! v i x) (loop (+ i 1))))))
        (define (length-sum v n)
          (let loop ((i 0) (sum 0))
            (if (= i n) sum (loop (+ i 1) (+ sum ({name}-length v))))))
        (define data ({constructor} {size} {sample}))
        (define sample {sample})
    """)
    env = compiler.env
    vector, value = env["data"], env["sample"]
    operations = (
        ("read__sum", (vector, size), size * value),
        ("literal__sum", (vector, size), size * value),
        ("write__all", (vector, size, value + value), size),
        ("length__sum", (vector, size), size * size),
    )
    times = tuple(measure(env[op], args, expected, trials) for op, args, expected in operations)
    assert env["read__sum"](vector, size) == size * (value + value)
    return times


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--types", choices=tuple(TYPES), nargs="+", default=list(TYPES))
    parser.add_argument("--size", type=int, default=326700)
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
    print(f"{'Type':<10}{'Read':>10}{'Literal':>10}{'Write!':>10}{'Length':>10}")
    compiler = Compiler({"__name__": "compiled_vector_benchmark"})
    compiler.run("(import (scheme base))")
    for tag in args.types:
        timings = exercise(compiler, tag, args.size, args.trials)
        print(f"{tag:<10}" + "".join(f"{ms:10.2f}" for ms in timings), flush=True)


if __name__ == "__main__":
    main()
