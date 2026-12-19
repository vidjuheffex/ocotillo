# Benchmarks

`make bench` times a set of small programs under CPython, Ocotillo, and
[Calysto Scheme](https://github.com/Calysto/calysto_scheme) 2.1.9 with its JIT
on and off. Run it from the repository root. It takes about two minutes.

## Results

These are the times of one call of each workload on an Apple M3 Pro with
CPython 3.12.4. The number in parentheses is the time as a multiple of the
Python program's.

| Workload | What it measures | CPython | Ocotillo | Calysto (JIT) | Calysto (no JIT) |
| --- | --- | ---: | ---: | ---: | ---: |
| `callcc` | Leaving a for-each early through an escaping continuation. | 1.10 ms | 8.02 ms (7.3x) | 614 ms (557x) | 760 ms (690x) |
| `closures` | Creating closures and assigning the variables they capture. | 3.13 ms | 3.51 ms (1.1x) | 1,236 ms (395x) | 1,153 ms (369x) |
| `deriv` | Symbolic differentiation: quoted data, symbols compared with eq?, and map. | 3.40 ms | 23.6 ms (6.9x) | 389 ms (114x) | 1,926 ms (566x) |
| `fib` | Non-tail recursion and small-integer arithmetic. | 4.65 ms | 4.81 ms (1.0x) | 5.27 ms (1.1x) | 3,511 ms (756x) |
| `interop` | Calling a Python function, math.isqrt, from a Scheme loop. | 4.35 ms | 4.82 ms (1.1x) | 2,639 ms (607x) | 2,632 ms (605x) |
| `lists` | Building and walking lists: cons, append, reverse, length, and recursion on cdr. | 0.82 ms | 25.0 ms (30x) | 270 ms (328x) | 1,114 ms (1,357x) |
| `mandelbrot` | Floating-point arithmetic in nested loops. | 2.00 ms | 2.06 ms (1.0x) | 433 ms (216x) | 2,461 ms (1,228x) |
| `mapfold` | Higher-order procedures: map, a fold, and composed lambdas. | 2.43 ms | 26.7 ms (11x) | 926 ms (382x) | 1,680 ms (692x) |
| `mutual` | Two procedures that tail-call each other 100,000 times. | 3.76 ms | 16.4 ms (4.4x) | 929 ms (247x) | 1,319 ms (350x) |
| `nqueens` | Counting the solutions of the 8 queens puzzle with lists and backtracking. | 1.32 ms | 11.6 ms (8.8x) | 149 ms (113x) | 912 ms (694x) |
| `sieve` | Sieve of Eratosthenes: vector reads and writes in nested loops. | 1.86 ms | 4.31 ms (2.3x) | 2,120 ms (1,139x) | 2,090 ms (1,123x) |
| `strings` | Building strings: number->string, string-append, and string-length. | 1.67 ms | 42.6 ms (26x) | 20.0 ms (12x) | 817 ms (490x) |
| `tailcall` | A counting loop written as a self tail call. | 6.74 ms | 6.95 ms (1.0x) | 14.0 ms (2.1x) | 5,435 ms (807x) |
| `tak` | Takeuchi function: deeply nested calls with three arguments. | 1.29 ms | 7.05 ms (5.5x) | 1.34 ms (1.0x) | 1,030 ms (798x) |
| | Geometric mean of the rows above, relative to CPython | 1.0x | 4.0x | 79x | 698x |
| `startup` | A new process that loads the implementation and prints `(+ 1 2)`. | 22.6 ms | 49.2 ms (2.2x) | 29.5 ms (1.3x) | 28.1 ms (1.2x) |

Ocotillo takes the Python program's time on `closures`, `fib`, `interop`,
`mandelbrot` and `tailcall`, because it compiles them to much the same
Python. It is slower in two places:

- Mutual tail calls still use a trampoline. Since these measurements, the
  compiler has learned to turn eligible self tail calls into loops, including
  the fold in `mapfold`, the final call in `tak` and the safety check in
  `nqueens`.
- Pairs and mutable strings are objects of Ocotillo's runtime, and the Python
  program has the built-in `list` and `str`. That is the cost in `lists`,
  `deriv` and `strings`.

Calysto's JIT compiles `fib`, `tak` and the loop in `tailcall` to Python
functions, and Calysto is faster than Ocotillo on `tak` and `strings`. The
other ten workloads run partly or wholly in its interpreter, from a hundred
to over a thousand times slower than the Python program. Among the things
that keep a procedure out of the JIT are `set!`, `begin`, a call to a
procedure it was passed, a call to a Python function, and `call/cc`. A named
`let` makes a new procedure each time the procedure around it is called, and
the JIT, which remembers what it compiled by procedure, starts again on each
one. That is the cost in `mandelbrot`.

## How it's measured

A workload is two files in `benchmarks/workloads`. `NAME.scm` is one Scheme
source that Ocotillo and Calysto both load unchanged, so it uses only the
forms the two share: Calysto 2.1.9 has no `do`, `when`, `values` or
`define-record-type`. `NAME.py` is the same program written by hand in
Python, with loops where the Scheme makes tail calls or recurs down a list,
and Python lists where it has pairs. That column is a floor for code on this
interpreter, not a third Scheme. `NAME.py` also has the value `run` must
return.

`NAME.ocotillo.scm` and `NAME.calysto.scm`, where they exist, are loaded
first. They hold what the two spell differently, which so far is the import
in `interop`.

The workloads are plain Scheme and aren't tuned for either implementation.
Each one is meant to measure one thing, so `set!` is only in `closures`.

Each implementation runs each workload in a process of its own. That process
loads the workload, checks what `run` returns, and calls it for at least a
second and at least three times, or until five seconds have passed. The time
shown is the fastest call, by which point Calysto's JIT has compiled what it
is going to. `startup` is timed from outside, as the fastest of ten new
processes.

The Ocotillo workload and compiler comparison workers use the same minimum
Python recursion limit as the CLI (100,000). This lets `lists` sum 1,000
elements with non-tail calls. Embedded sessions keep the host's limit.

## Running it

The newer `selftail` workload sums the same 300,000 integers as `tailcall`.
Compare them to measure ordinary procedure recursion alongside a named
`let` loop.

`buildlist` isolates the `range-list` construction in `lists`. It builds
the same 40 lists of 500 elements and checks the first two elements of
each. The compiler now turns `range-list` into a loop by tail recursion
modulo `cons`. The recursive addition in `sum-list` still uses the Python
stack and preserves the order of floating-point additions. The table
above predates `selftail`, `buildlist` and `callbacks`.

`callbacks` passes literal lambdas to single-list `map` and `for-each`.
It builds the input list before timing begins. In `mapfold`, the mapping
procedure is a closure returned by `compose`, and the workload defines
its own accumulator-first `fold`. Neither workload uses the SRFI 1 fold.

```sh
make bench
make bench ARGS="selftail tailcall mapfold -i ocotillo"
make bench ARGS="buildlist lists -i ocotillo"
make bench ARGS="callbacks mapfold -i ocotillo"
make bench ARGS="fib tak -i ocotillo -i calysto"
make bench ARGS="--json results.json"
```

Naming workloads or implementations times only those, and `ARGS=--help`
lists the other options. The table goes to standard output and the progress
to standard error.

The benchmark has an environment of its own in `benchmarks/.venv` and a build
cache in `benchmarks/.scheme-build`. It runs on Python 3.12, since yasi,
which Calysto depends on, doesn't build on Python 3.14.
`make bench BENCH_PYTHON=3.13` picks another version. Check the platform that
the last line of output names: an x86-64 Python on Apple silicon runs under
Rosetta.

`uv run python benchmarks/run.py` runs in the project's own environment,
which doesn't have Calysto, and times CPython and Ocotillo alone.

To add a workload, write `NAME.scm`, which defines `(run)` and begins with a
comment saying what it measures, and `NAME.py`, which defines `run` and
`EXPECTED`.

## Compiler and language server comparisons

Use the following opt-in benchmarks to compare the current checkout with a
baseline checkout on the same machine. The compiler comparison checks workload
results and emitted Python while measuring cold startup, compilation and
runtime. The editor comparison measures actual stdio hover requests on a small
document and a synthetic multi-library project. Timings are reported as medians,
not hard pass/fail thresholds.

For example, these historical commits reproduce the original compiler and
initial language-server baselines:

```sh
git worktree add --detach ../ocotillo-compiler-baseline a8a1e9e65e590d018bbfcb61619eec816a6d8668
git worktree add --detach ../ocotillo-lsp-baseline a47f9ba7f07989db26ad1a5fdcfdf8bd502f8cb8
uv sync --locked --python 3.12 --project ../ocotillo-lsp-baseline
uv run --locked --python 3.12 python benchmarks/compare_compiler.py \
  --baseline ../ocotillo-compiler-baseline --previous ../ocotillo-lsp-baseline
uv run --locked --python 3.12 python benchmarks/compare_lsp.py \
  --baseline ../ocotillo-lsp-baseline
```

Later compatible checkouts can be used instead. The language-server comparison
expects a baseline environment in its checkout's `.venv` and verifies that
both interpreters load their own checkout. These comparisons are developer
benchmarks rather than duplicate regression-test workflows.

For incremental analysis work, compare against 0.8.0 on the same machine:

```sh
git worktree add --detach ../ocotillo-080 v0.8.0
uv sync --locked --python 3.12 --project ../ocotillo-080
uv run --locked --python 3.12 python benchmarks/compare_lsp.py \
  --baseline ../ocotillo-080 --case transitive
```

The generated transitive fixture has eight sibling libraries sharing an
included macro-heavy dependency, with renamed and reexported bindings. The
benchmark measures hover, definition, completion and signature help in
separate server sessions, verifying results on every request. Each session
reports cold (first request), cached, entry-edit and unrelated-edit latency.
The client does not request push diagnostics, so these are query latencies
rather than background diagnostic timings. The corresponding transport test
also checks diagnostics and changes to the included source on disk and in an
unsaved buffer. Use `--trials 1 --edits 3` for a quick smoke run.

## Packed numeric vector benchmarks

The opt-in runtime benchmark measures the public SRFI 160 procedures for
reads, writes and conversion from a heterogeneous vector, with direct
Python packed-array operations as a reference for non-complex types. It uses
median CPU time after a warmup; it does not measure compiled Scheme loops
or complete applications, and has no timing-based CI assertions.

```sh
uv run --locked python benchmarks/numeric_vectors.py
uv run --locked python benchmarks/numeric_vectors.py --types f64 u32 --size 326700 --trials 5
git worktree add --detach ../ocotillo-vector-baseline v0.11.4
uv run --locked python benchmarks/numeric_vectors.py --checkout ../ocotillo-vector-baseline
```

Run both checkouts on the same interpreter and machine. The benchmark
selects the requested checkout before importing Ocotillo and reports the
actual module path, Python version and platform. The baseline must use
compatible dependencies; otherwise run the benchmark with its own
environment. All twelve types are available via `--types`.

Use `--bulk` to measure full-vector fill, copy!, reverse!, reverse-copy and
append separately from scalar access. The append workload combines two
vectors of the selected size; the other operations process one vector.
Results are checked before timing.

```sh
uv run --locked python benchmarks/numeric_vectors.py --bulk --types f64 u32 u8 c128
uv run --locked python benchmarks/numeric_vectors.py --bulk --checkout ../ocotillo-vector-baseline
```

All bulk measurements use the real public SRFI 160 bindings, so a baseline
checkout includes its own validation and storage overhead.

### Compiled Scheme vector loops

Use the separate compiler benchmark to measure actual emitted Scheme
loops: dynamic-index reads, literal-index reads, writes in effect position,
and length queries. It verifies results, excludes compilation and vector
allocation from timing, and reports CPU-time medians.

```sh
uv run --locked python benchmarks/compiled_vectors.py
git worktree add --detach ../ocotillo-compiler-baseline v0.11.5
uv run --locked python benchmarks/compiled_vectors.py --checkout ../ocotillo-compiler-baseline
```

These timings include the loop and accumulation, unlike the runtime
benchmark above. Complex reads and writes are checked-path controls;
ordinary literal-index access now performs checks previously omitted.


The compiler benchmark also exercises the counted-loop fast path when
the initial counter and its back edge prove a nonnegative exact integer
induction variable. To isolate the loop specialization from scalar access
changes, compare against the commit preceding this optimization rather
than the 0.11.5 release. Non-integer or changing loop bounds and loops
with captured counters remain on the checked loop path.

### Compiled Scheme numeric operations

The numeric runtime benchmark measures binary division and exact conversion
in compiled Scheme loops, including exact arithmetic controls. The chart
lookup combines inexact division, rounding and exact integer conversion with
positive and negative coordinates. Each workload checks its result and
exactness, and reports median CPU time excluding compilation and warmup.

```sh
uv run --locked python benchmarks/compiled_numeric.py
git worktree add --detach ../ocotillo-numeric-baseline v0.12.0
uv run --locked python benchmarks/compiled_numeric.py --checkout ../ocotillo-numeric-baseline
```

Alternate runs on the same interpreter and machine. These measurements are
isolated numeric kernels, not whole-application performance estimates.

### Calculated vector operands

The calculated-operand benchmark measures compiled direct reads (a control),
offset reads, computed setter values, and a row interpolation loop with
computed neighbor indices and nested reads. Both ordinary vectors and
SRFI 160 f64vectors are tested. It checks sums and complete result buffers
outside the timed regions and reports median CPU time.

```sh
uv run --locked python benchmarks/compiled_vector_operands.py
git worktree add --detach ../ocotillo-vector-operands-baseline v0.12.1
uv run --locked python benchmarks/compiled_vector_operands.py --checkout ../ocotillo-vector-operands-baseline
```

The benchmark exercises guarded calculated operands without sharing guards
across accesses. Compare alternating runs on the same interpreter; these
are isolated kernels rather than end-to-end mesh timings.

### Proven vector scalar guards

This benchmark measures affine index expressions, packed literal and
calculated writes whose scalar validity can be proven, and direct read and
dynamic write controls. It checks the sums and complete result buffers
outside the timed regions and reports median CPU time.

```sh
uv run --locked python benchmarks/compiled_vector_guards.py
uv run --locked python benchmarks/compiled_vector_guards.py --checkout ../ocotillo-vector-guards-baseline
```

Use a checkout at the preceding compiler change as the baseline. Alternate
runs on the same interpreter and machine. These are isolated kernels, not
whole-application measurements. Callable/receiver checks are retained at
every access; unknown arithmetic or values still use dynamic guards.
