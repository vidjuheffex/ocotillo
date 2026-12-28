"""Measure compiled SRFI 214 and 250 operations and retained Python allocations."""

import argparse
import gc
from pathlib import Path
import platform
from statistics import median
import sys
from time import process_time_ns
import tracemalloc


PROGRAM = """
(import (scheme base) (srfi 128) (srfi 214) (srfi 250))
(define cmp (make-comparator exact-integer? = < (lambda (k) k)))
(define (flex n)
  (let ((v (flexvector)))
    (do ((i 0 (+ i 1))) ((= i n) v) (flexvector-add-back! v i))))
(define (table n)
  (let ((t (make-hash-table cmp)))
    (do ((i 0 (+ i 1))) ((= i n) t) (hash-table-set! t i i))))
(define (reads v n)
  (do ((i 0 (+ i 1)) (s 0 (+ s (flexvector-ref v i)))) ((= i n) s)))
(define (drain v n)
  (do ((i 0 (+ i 1)) (s 0 (+ s (flexvector-remove-back! v)))) ((= i n) s)))
(define (lookup t n)
  (do ((i 0 (+ i 1)) (s 0 (+ s (hash-table-ref t i)))) ((= i n) s)))
(define (walk t n)
  (hash-table-fold-left (lambda (s k v) (+ s v)) 0 t))
(define (erase t n)
  (do ((i 0 (+ i 1)) (s 0 (+ s (hash-table-delete! t i)))) ((= i n) s)))
"""


def measure(env, constructor, operations, size, trials):
    """Time fresh containers per trial and measure live bytes separately."""
    build = env[constructor]
    checksum = size * (size - 1) // 2
    for op in (constructor, *operations):
        times = []
        for trial in range(trials + 1):
            create = op == constructor
            args = (size,) if create else (build(size), size)
            gc.collect()
            start = process_time_ns()
            result = env[op](*args)
            elapsed = process_time_ns() - start
            if create:
                result = env[operations[0]](result, size)
            if result != (size if op == "erase" else checksum):
                raise AssertionError((op, result))
            if trial:
                times.append(elapsed / 1e6)
        print(f"{op:8} {median(times):9.3f} ms", flush=True)

    gc.collect()
    tracemalloc.start()
    try:
        items = build(size)
        gc.collect()
        retained = tracemalloc.get_traced_memory()[0]
        print(f"{constructor:8} {retained / size:9.1f} live bytes/item")
        del items
    finally:
        tracemalloc.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    if min(args.size, args.trials) < 1:
        parser.error("size and trials must be positive")
    sys.path.insert(0, str(args.checkout.resolve()))
    from ocotillo.lang.module import Compiler

    compiler = Compiler({"__name__": "collection_benchmark"})
    compiler.run(PROGRAM)
    print(f"Python {platform.python_version()}, n={args.size}, median of {args.trials} CPU times")
    measure(compiler.env, "flex", ("reads", "drain"), args.size, args.trials)
    measure(compiler.env, "table", ("lookup", "walk", "erase"), args.size, args.trials)


if __name__ == "__main__":
    main()
