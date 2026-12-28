# Cooperative futures on desktop

**Ship one-shot waits.** Keep direct Scheme procedures as the normal Python
entry, use asyncio for an `async` body on a running desktop loop and let
[Reactive Qt](https://github.com/vidjuheffex/ocotillo-reactive/pull/4)
drive signal and mount handlers. No scheduler flag or greenlet is needed.
Desktop `spawn`, `make-eager-future` and demanded lazy futures continue
to run on workers. The browser uses its existing JSPI implementation.

The [compiler audit](https://github.com/vidjuheffex/ocotillo/blob/e503b99d668cafafbb4b579b537c9469d6f1fd87/experiments/selective-cps.md#compiler-and-runtime-audit)
and [persistent continuation comparison](https://github.com/vidjuheffex/ocotillo/blob/e503b99d668cafafbb4b579b537c9469d6f1fd87/experiments/recursive-calls.md)
describe earlier research revisions. The current diff excludes the alternative
compilers, their test harnesses and the opt-in switch.

## Compiler and runtime

A futures import marks the module, including a rename or re-export. The
emitter retains the original Python definitions as data in these modules.
Each top-level definition registers its code and nested code by identity.
The first cooperative call derives a generator entry from that source.
This costs time and storage at compilation and additional latency on the
first cooperative call. Decorators and defaults run once. Both entries
share live closure cells, and a closure created while suspended is an
ordinary callable when handed to Python.

Non-tail calls can delegate directly to a known generator entry. Identity
checks handle rebinding, and after 32 levels the driver takes over. The
trampoline replaces tail frames. A pending wait keeps the remaining
generator frames alive, with the current parameter cells, stack identity
and exception handlers. Each parked stack can be resumed once. Each turn
restores the host environment on exit, including on error. Calling a
Scheme function through an arbitrary synchronous Python callback cannot
suspend that Python frame. A pending wait there raises a diagnostic.
Independently compiled synchronous libraries that invoke callbacks have
the same restriction.

An asyncio task signals readiness with the existing SRFI record and
notification machinery. A zero-timeout demand starts dormant work and
handles immediate completion. Subscriptions support withdrawal and shared
waiters. Qt uses its own timer and callback queue and flushes a reactive
batch per turn. A blocking Python function still occupies the calling
thread. Use worker thunks for blocking I/O or long CPU work.

The implementation does not clone frames. A Scheme escape can cross a
suspension within its dynamic extent. Re-entering an expired `call/cc`
would require persistent continuations, restoration of dynamic-wind paths
and a policy for foreign calls. The one-shot driver cannot supply that.

## Reproduce the comparison

Use separate source trees with the same CPython and dependencies. From the
candidate root, the measured command on Linux was

```sh
taskset -c 4 .venv/bin/python benchmarks/cooperative/compare.py ../ocotillo-main
```

[Raw samples](results.json) compare main `f3885a9` and candidate `7bfbc39`
on CPython 3.12.16, Linux x86-64. Each of five pairs starts fresh processes
with separate caches. Both import SRFI 290. The controller alternates
which process goes first, timing four warm samples per workload per pair.
All results are checked. Times are wall-clock medians. The compiler timing
includes source compilation, execution of definitions and Python rendering.
It excludes imports. The two small async workloads average 100 successive
operations per sample, each with a real SRFI future, readiness subscription,
loop notification and final retrieval. Main uses threads and the candidate
uses asyncio. These are end-to-end measurements, including scheduling.

The geometric mean of the 19 direct runtime ratios was **0.996×** and
the 17 standard workloads alone measured **0.998×**. All 19 direct
function bodies matched as Python syntax trees, including nested definitions.
Individual medians varied on this shared host. Treat the direct results
as parity. Compiling and loading after a futures import cost **1.22×**
on the geometric mean, with a median increase of **0.57 ms** per source.

| Workload | Main, ms | Candidate, ms | Ratio |
| --- | ---: | ---: | ---: |
| buildlist | 4.213 | 4.154 | 0.99× |
| callbacks | 3.283 | 3.471 | 1.06× |
| callcc | 17.865 | 18.396 | 1.03× |
| closures | 7.854 | 6.864 | 0.87× |
| deriv | 32.983 | 34.018 | 1.03× |
| fib | 10.854 | 10.531 | 0.97× |
| interop | 14.269 | 13.421 | 0.94× |
| lazy-calls | 4.199 | 3.866 | 0.92× |
| lists | 28.967 | 28.038 | 0.97× |
| mandelbrot | 5.339 | 5.922 | 1.11× |
| mapfold | 30.611 | 31.513 | 1.03× |
| mutual | 35.602 | 35.480 | 1.00× |
| nqueens | 10.031 | 9.639 | 0.96× |
| recursive-calls | 8.273 | 8.503 | 1.03× |
| selftail | 20.326 | 21.500 | 1.06× |
| sieve | 14.137 | 13.324 | 0.94× |
| strings | 41.704 | 41.924 | 1.01× |
| tailcall | 14.144 | 14.623 | 1.03× |
| tak | 9.416 | 9.464 | 1.01× |
| async-nested | 0.310 | 0.195 | 0.63× |
| async-single | 0.156 | 0.067 | 0.43× |
| inside-callbacks | 3.868 | 4.570 | 1.18× |
| inside-interop | 13.860 | 16.050 | 1.16× |
| inside-lazy-calls | 4.977 | 9.594 | 1.93× |
| inside-nqueens | 10.296 | 11.791 | 1.15× |
| inside-recursive-calls | 9.494 | 14.645 | 1.54× |
| inside-selftail | 21.095 | 20.820 | 0.99× |

The `inside-` cases execute the same checked workload inside `(async (run))`.
They show why measuring only cold and warm direct calls is insufficient.
The two probes with an untaken wait branch are the most expensive, at
1.93× and 1.54×. The stack is retained across actual suspension without
replaying previous work. A possible suspension can still require generator
activations before a wait occurs. Use these measurements when deciding how
much computation belongs on an event-loop thread.
