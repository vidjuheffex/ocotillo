# Higher-order inference and the default compiler decision

**Do not ship this version.** The higher-order cases improved, but ordinary
synchronous workloads still suffer large regressions. There is no release
flag, new SRFI binding or change to the installed compiler in this revision.
This supersedes the performance assessment in [the previous report](effects.md).

## Measurements

Linux x86-64, CPython 3.14.11. Main is `f3885a90cea59b21d2241563d61a6782ba2ad3b7`.
Previous is the tree of PR 177 at `16d684060dba19ba5ab91724774a362c7717a4a7`.
The candidate is the guarded compiler in this revision. Main uses the
ordinary compiler. All variants bootstrap, import SRFI 290 and run the same
Scheme sources, including the Python import for interop. None of these are
raw asyncio timings. The input suite matches main.

Median milliseconds for a warmed `run` call. Each variant had three fresh
processes with rotated execution order and separate build directories.
Each process checked a warmup and three timed calls against the fixture's
expected value. Dashes mark workloads omitted from the previous-revision
comparison. Ratios above 1 mean slower than main. The route describes entry
to `run`. A resumable entry can still call guarded helpers.

| Workload | Main | Previous | Candidate | Candidate/main | Entry |
| --- | ---: | ---: | ---: | ---: | --- |
| buildlist | 2.99 | — | 2.51 | 0.84× | guarded |
| callbacks | 2.55 | 27.27 | 3.25 | 1.27× | guarded |
| callcc | 13.20 | — | 366.60 | 27.77× | resumable |
| closures | 5.59 | 89.21 | 6.22 | 1.11× | guarded |
| deriv | 25.39 | — | 844.54 | 33.26× | resumable |
| fib | 6.41 | 6.63 | 7.05 | 1.10× | guarded |
| interop | 8.26 | — | 248.42 | 30.07× | resumable |
| lists | 16.91 | — | 16.21 | 0.96× | guarded |
| mandelbrot | 4.16 | 4.84 | 4.27 | 1.02× | guarded |
| mapfold | 20.65 | 459.84 | 22.82 | 1.10× | guarded |
| mutual | 31.02 | 30.76 | 31.35 | 1.01× | guarded |
| nqueens | 8.04 | — | 6.85 | 0.85× | guarded |
| selftail | 14.71 | 15.81 | 14.83 | 1.01× | guarded |
| sieve | 13.59 | — | 314.27 | 23.13× | resumable |
| strings | 32.13 | — | 161.72 | 5.03× | resumable |
| tailcall | 12.41 | — | 12.31 | 0.99× | guarded |
| tak | 7.12 | — | 7.24 | 1.02× | guarded |

Across all 17 files, median total load time per process rose from 45.63 ms
to 79.14 ms. This measures compilation, linking and top-level execution after
bootstrap and imports. It is separate from the warmed execution times.

The candidate ran mapfold 20.2× faster than the previous revision, closures
14.3× faster and callbacks 8.4× faster. Five entries still take the resumable
path, costing 5.0× to 33.3× main. All warmups and timed results matched.
The targeted suite passed 66 tests on this Python, plus eight offscreen
PySide6 tests against the companion Qt driver.

[Raw timings and input trees](results/higher-order.json) include all samples.
Small differences on this shared machine should be treated as noise. No CI
timings, GUI latency measurements or browser benchmarks are included.

## What changed

A Scheme library cannot decide which parts of the surrounding continuation
the compiler has to save. The analysis therefore operates on expanded IR.
For example, if `fold` invokes argument 0 and `relay` forwards argument 1 to
that slot, `relay` requires a safe argument 1. A caller can satisfy the
requirement with a verified callback, or pass the requirement up another
level. Repeated propagation handles recursive groups. Uses as ordinary data
propagate separately, so a factory result passed through an identity
function cannot leak a private closure with stale globals.

The analysis checks local lambdas, named callbacks, simple factories,
composition, numeric operators and a small set of known list operations.
It recognizes runtime procedures by identity, including aliases. Every
guarded entry checks transitive bindings and data before running the body.
Unknown callback targets and changed dependencies use resumable blocks.
A test replaces a helper with a pending SRFI wait and resumes once. Another
replaces a named callback with a capture and invokes the saved continuation.
The tests also cover writes to captured variables, cyclic input and Python
operator overloads.

A first timing run exposed a separate regression. Restoring tail transfers
for all global calls forced `cons` through the trampoline and disabled
tail recursion modulo cons. Restricting restoration to Scheme definitions
in the graph restores the original code generation. A regression test
builds 20,000 cells without increasing the test process's recursion limit.

## What still blocks shipment

- Checking a mutable numeric list requires walking it before the body runs.
  This adds linear time even for a procedure that only needs the first item.
  Caching the check by identity would miss in-place mutation. The analysis
  assumes a single owner and stable bindings during each direct region.
- Calls through an unclassified Python binding, general vectors, strings and
  symbolic data can still pull an entire loop into resumable blocks. The next
  compiler change should keep the loop in ordinary generated Python and
  materialize a continuation only at a possible control transfer. A foreign
  function may invoke Scheme, so assuming every Python call is safe would
  lose continuation state.
- Persistent frames support repeated reentry inside a selected boundary.
  Full multi-shot call/cc across arbitrary Scheme, live foreign frames and
  task boundaries remains unresolved. Ordinary module loading, cached code,
  exception handlers and parameter state need end-to-end validation.
- The [Reactive Qt driver](https://github.com/vidjuheffex/ocotillo-reactive/pull/4)
  queues work on Qt's application thread. It requires neither asyncio nor
  greenlets on that path. The existing installed Reactive handler still uses
  greenlets. Shipping requires automatic host integration, including ordinary
  callbacks. Native asyncio and browser JSPI have distinct suspension
  mechanisms. This revision leaves the browser implementation alone.

## Reproduce

With separate checkouts of main and the previous revision at the commits
above, use one Python environment with Ocotillo's dependencies installed.

```sh
python -m unittest discover -s tests -p 'test_*cps_experiment.py'
python experiments/benchmark_higher_order.py ../ocotillo-main ../ocotillo-previous
```
