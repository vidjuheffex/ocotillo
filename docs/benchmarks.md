# Benchmarks

`make bench` times a set of small programs under CPython, Ocotillo, and
[Calysto Scheme](https://github.com/Calysto/calysto_scheme) 2.1.9 with its JIT
on and off. A full run from the repository root takes about three minutes.

## Profiling a program

On desktop Python, put any combination of the profiling options before
the filename. Reports go to standard error, leaving standard output and
program arguments available to the application.

```sh
ocotillo --profile program.scm 2> runtime.txt
ocotillo --profile-compile --profile-memory program.scm 2> startup.txt
```

- `--profile` lists the 25 most expensive Scheme locations and 25 runtime
  functions by self time. Self time excludes time in callees. The calls
  column counts generated Python calls. A tail loop can run many iterations
  in one call, and a single continuation can invoke several helpers.
- `--profile-compile` lists 25 compiler hotspots, including expansion,
  continuation lowering, Python AST processing and Python compilation.
  Groups follow the implementation functions. For example, runtime routines
  invoked by the reader appear under Runtime. Python compilation can include
  imports. The tables omit unrelated host code and do not sum to elapsed time.
- `--profile-memory` shows current and peak traced Python bytes and up to
  15 allocation sites with the largest positive change in live bytes since
  program startup. Tracing covers the process, including profiler overhead.
  Native allocations can be absent. An existing Python trace keeps its
  original peak. Timing profiles cover the calling thread.

Direct procedures use qualified names such as `sample/read-field` and
the enclosing Scheme definition's location, including definitions read
by `include`. The markers distinguish fresh `[direct]` code, continuation
code `[CPS]` and warm `[cached]` code. Cached procedures without a source
mapping use the generated Python location. CPS helpers can share a row.

The Scheme to runtime table breaks down direct calls by caller and callee.
Its self times overlap the Runtime table. Each timing session covers one
thread. Invoke `with-profile` inside a worker to record that worker separately.
Worker headers include the thread name and identifier.

To compare cold and warm compilation
under normal settings, run twice with the same initially empty `--build-dir`.

To isolate an operation after startup, import the profiler before defining
the procedures of interest and run the program without CLI timing flags.

```scheme
(import (scheme base) (scheme write) (ocotillo profile))
(define (sum-to n)
  (let loop ((i n) (total 0))
    (if (zero? i) total (loop (- i 1) (+ total i)))))
(write (with-profile (lambda () (sum-to 100000))))
```

`with-profile` returns the thunk's values and propagates exceptions.
Nested calls share the outer timing report, including a CLI timing report.
Previously compiled code may show generated names. The thunk runs
synchronously across a Python callback boundary. Use whole-program profiling
when a continuation must resume outside the thunk. Confirm improvements
with unprofiled timings because tracing changes execution costs.

## Results

These measurements are from [Ocotillo `d635d31`](https://github.com/vidjuheffex/ocotillo/commit/d635d314658a9969d402aa5c19172a0920315ddb)
on December 19, 2026, using an Apple M3 Pro, macOS 15.8.3 and arm64
CPython 3.12.14. This revision includes six optimizations since 0.15.1.

Across the 17 workloads, the geometric mean of Ocotillo’s runtime relative
to hand-written Python was **3.3×**. The corresponding ratios for Calysto
were **90×** with its JIT and **785×** without it. Each cell shows the
fastest run and its ratio to CPython. The mean gives each workload equal
weight and excludes startup.

| Workload | What it measures | CPython | Ocotillo | Calysto (JIT) | Calysto (no JIT) |
| --- | --- | ---: | ---: | ---: | ---: |
| `buildlist` | Build 40 lists of 500 cells | 0.33 ms | 1.93 ms (5.8x) | 227 ms (686x) | 393 ms (1,185x) |
| `callbacks` | Square and sum 10,000 elements with literal lambdas | 0.36 ms | 1.48 ms (4.2x) | 728 ms (2,045x) | 768 ms (2,159x) |
| `callcc` | Escape early from `for-each` | 1.23 ms | 8.46 ms (6.9x) | 645 ms (524x) | 795 ms (645x) |
| `closures` | Create closures and update captured variables | 3.53 ms | 3.72 ms (1.1x) | 1,293 ms (366x) | 1,188 ms (337x) |
| `deriv` | Differentiate symbolic expressions | 3.54 ms | 18.4 ms (5.2x) | 425 ms (120x) | 2,004 ms (566x) |
| `fib` | Compute `(fib 25)` recursively | 5.16 ms | 5.15 ms (1.0x) | 6.00 ms (1.2x) | 3,720 ms (721x) |
| `interop` | Call Python’s `math.isqrt` in a loop | 4.17 ms | 5.07 ms (1.2x) | 2,726 ms (653x) | 2,752 ms (660x) |
| `lists` | Build, append, reverse and sum lists | 0.80 ms | 13.5 ms (17x) | 235 ms (292x) | 1,173 ms (1,459x) |
| `mandelbrot` | Run floating-point loops | 2.02 ms | 2.05 ms (1.0x) | 437 ms (217x) | 2,558 ms (1,268x) |
| `mapfold` | Map a composed closure and fold twice | 2.61 ms | 12.8 ms (4.9x) | 965 ms (370x) | 1,771 ms (679x) |
| `mutual` | Make 100,000 mutual tail calls | 3.61 ms | 17.7 ms (4.9x) | 979 ms (272x) | 1,332 ms (370x) |
| `nqueens` | Solve the eight queens puzzle | 1.39 ms | 5.62 ms (4.1x) | 154 ms (111x) | 993 ms (716x) |
| `selftail` | Sum 300,000 integers with a recursive procedure | 6.73 ms | 9.41 ms (1.4x) | 14.5 ms (2.2x) | 5,995 ms (891x) |
| `sieve` | Find primes using a vector | 1.89 ms | 7.46 ms (3.9x) | 2,221 ms (1,175x) | 2,201 ms (1,164x) |
| `strings` | Convert integers and append strings | 1.75 ms | 23.0 ms (13x) | 22.3 ms (13x) | 873 ms (498x) |
| `tailcall` | Sum 300,000 integers with a named `let` | 6.76 ms | 7.24 ms (1.1x) | 15.7 ms (2.3x) | 5,565 ms (823x) |
| `tak` | Evaluate the recursive Takeuchi function | 1.38 ms | 5.22 ms (3.8x) | 1.65 ms (1.2x) | 1,074 ms (780x) |
| | Geometric mean relative to CPython | 1.0x | 3.3x | 90x | 785x |
| `startup` | Start a process and print the sum of 1 and 2 | 17.0 ms | 56.1 ms (3.3x) | 26.7 ms (1.6x) | 26.2 ms (1.5x) |

Ocotillo and hand-written Python were within 2% of each other on `fib` and
`mandelbrot`. The largest gaps were `lists` (17×) and `strings` (13×).
Calysto with its JIT was faster than Ocotillo on two workloads, `tak`
and `strings`. On `strings` the difference was less than a millisecond.

Restricting this run to the 14 workloads in the 0.15.1 repository gives 3.3× for
Ocotillo, 81× for Calysto with its JIT and 703× without it.

## Change since 0.15.1

Across all 17 workloads, the geometric mean runtime fell **29.7%**
[between 0.15.1 and `d635d31`](https://github.com/vidjuheffex/ocotillo/compare/v0.15.1...d635d314658a9969d402aa5c19172a0920315ddb).
On the original 14 workloads it fell **22.3%**. The biggest gain came from `selftail`,
one of the three new workloads. Its ordinary recursive procedure now
runs as a loop. Among the original programs, `mapfold` and `nqueens`
each took less than half their previous time.

This comparison uses **median** times from a separate run on the same
machine. Both revisions ran the same 17 programs with the same recursion
limit. Negative changes mean less elapsed time. Percentages use the
measurements before rounding to two decimal places.

| Workload | 0.15.1 runtime | `d635d31` runtime | Runtime change | Compile and setup change |
| --- | ---: | ---: | ---: | ---: |
| `selftail` | 63.14 ms | 9.36 ms | −85.2% | +36.4% |
| `mapfold` | 29.79 ms | 13.55 ms | −54.5% | +43.0% |
| `nqueens` | 12.53 ms | 5.78 ms | −53.9% | +66.0% |
| `lists` | 27.32 ms | 13.94 ms | −49.0% | +64.6% |
| `strings` | 42.42 ms | 23.12 ms | −45.5% | +2.8% |
| `tak` | 8.03 ms | 5.43 ms | −32.3% | +26.5% |
| `buildlist` | 3.02 ms | 2.11 ms | −30.2% | +87.7% |
| `deriv` | 24.42 ms | 18.84 ms | −22.8% | +29.3% |
| `callbacks` | 2.60 ms | 2.17 ms | −16.6% | +14.7% |
| `tailcall` | 7.41 ms | 7.15 ms | −3.5% | −3.5% |
| `closures` | 3.96 ms | 3.82 ms | −3.4% | +2.0% |
| `callcc` | 8.76 ms | 8.73 ms | −0.3% | +8.2% |
| `sieve` | 7.67 ms | 7.65 ms | −0.3% | 0.0% |
| `fib` | 5.45 ms | 5.44 ms | −0.1% | +1.8% |
| `mandelbrot` | 2.12 ms | 2.12 ms | −0.1% | +0.7% |
| `interop` | 5.15 ms | 5.18 ms | +0.6% | +2.0% |
| `mutual` | 18.98 ms | 19.42 ms | +2.3% | +0.8% |

The geometric mean time for compilation and top-level setup rose **19.8%**.
The median extra time across workloads was **0.074 ms**. For example, `buildlist` took
0.49 ms to compile and set up in 0.15.1 and 0.91 ms at `d635d31`.
Each subsequent call saved about 0.91 ms. The largest absolute setup
increase was 0.70 ms for `nqueens`.

The small increases on `interop` and `mutual` did not repeat. Both
produced identical Python on the two revisions. A separate check with
ten fresh processes per revision measured −0.8% and −1.1%, respectively.

Startup was similar on both revisions. In a separate comparison with
warm library caches, the median of ten new processes was 59.86 ms on
0.15.1 and 59.44 ms on `d635d31`.

## How it's measured

Ocotillo and Calysto load the same `NAME.scm` in `benchmarks/workloads`.
The hand-written `NAME.py` supplies the CPython baseline and the expected
return value. Python uses native lists where Scheme uses pairs, and loops
for some recursive functions. The ratios therefore include differences in
data representation and algorithm. The two Scheme implementations load
separate import files for `interop`.

For the cross-implementation table, each workload runs in a fresh process
for each implementation. The runner checks every result and reports the
fastest call to `run` after loading. It stops after at least three calls and
one second of samples, or as soon as a call takes the elapsed time past
five seconds. For `startup`, the runner times ten new processes from
outside and reports the fastest one.

For the release comparison, `benchmarks/compare_compiler.py` alternates
fresh processes between revisions and checks each workload’s result.
It warms the base library before measuring compilation and top-level
evaluation. It measures execution separately in seven batches per
workload. Each invocation reports medians over three trials per revision.
The table uses the median of three such reports for each revision.

The Ocotillo workload and compiler comparison workers use the same minimum
Python recursion limit as the CLI (100,000). This lets `lists` sum 1,000
elements with non-tail calls. Embedded sessions keep the host's limit.

### Reading the workloads

`selftail` sums the same 300,000 integers as `tailcall`.
Compare them to measure ordinary procedure recursion alongside a named
`let` loop.

`buildlist` isolates the `range-list` construction in `lists`. It builds
the same 40 lists of 500 elements and checks the first two elements of
each. The compiler now turns `range-list` into a loop by tail recursion
modulo `cons`. The recursive addition in `sum-list` still uses the Python
stack and preserves the order of floating-point additions.

`callbacks` passes literal lambdas to single-list `map` and `for-each`.
It builds the input list before timing begins. In `mapfold`, the mapping
procedure is a closure returned by `compose`, and the workload defines
its own accumulator-first `fold`. Neither workload uses the SRFI 1 fold.

## Running it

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
`make bench BENCH_PYTHON=3.13` picks another version. Check the platform
on the last line of output. An x86-64 Python on Apple silicon runs under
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

To repeat the release comparison, run the script from the revision being
measured. It supplies the workloads for both checkouts, including programs
added after the baseline release.

```sh
git worktree add --detach ../ocotillo-0151 v0.15.1
for trial in 1 2 3; do
  uv run --locked --python 3.12 python benchmarks/compare_compiler.py \
    --baseline ../ocotillo-0151 > "comparison-$trial.log"
done
```

The following historical commits reproduce the original compiler and
initial language-server baselines.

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

## Flexvectors and insertion-ordered hash tables

Run `uv run python benchmarks/collections_storage.py --size 1024 --trials 5`.
Use `--checkout /path/to/other/checkout` to run the same workload against
another revision in a separate process.

The benchmark compiles the Scheme procedures once, discards a warmup, and
reports median CPU time for each operation across the whole collection.
Construction uses successive integers. The table uses the identity hash,
so sequential deletion exercises a contiguous cluster of occupied buckets.
The benchmark checks sums and deletion counts outside the timed sections.

Live bytes per item count Python allocations still traced after building a
fresh collection and collecting garbage. They include any newly allocated
payloads and exclude temporary allocations that have already been released.
Compare results on the same Python build. Custom comparators, key collisions,
and different deletion orders can change the results substantially.
