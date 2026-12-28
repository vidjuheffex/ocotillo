# Guarded selection, dynamic state and host scheduling

Research on top of the [compiled block experiment](compiled-cps.md). No
installed Ocotillo files or SRFI exports change. The experiment still needs
a host to select this compiler.

## Which activations can stay direct?

The new emitter keeps the original Python function definition alongside its
compiled-block alternative. After expansion, the linker solves a fixed point
over the local module's global call graph. Effects include possible suspension,
possible capture, and their union for unknown operations. Cycles and forward
references propagate effects to their callers. A separate eligibility test
restricts direct specialization to a numeric subset. Expressions outside the
subset stay on the resumable path. This distinction matters because an effect
summary is only as current as the bindings it observed.

For an eligible group, the linker builds a private namespace of ordinary
Python procedures. A guarded entry checks the current identity of every
transitive dependency, plus argument types. It can then execute all the
recursive calls in the group with Ocotillo's stock optimizations. A changed
binding falls back before executing any body, so effects are never replayed.
Restoring the binding can restore the fast path. A higher-order entry can
specialize when the callback is an identity-checked direct numeric leaf
from the same compilation. Unknown callbacks, writes, nested closure escape
and imported procedures remain conservative. A false-positive direct
classification would lose control state at suspension.

This experiment assumes a single owner and stable bindings during each
synchronous numeric region. Concurrent Python writes, tracing hooks that
mutate globals, and arbitrary mutation of Python function objects are outside
the proof. The clones retain module objects and cost extra compilation time
and memory, neither measured here. Production integration needs module/cache
invalidation, source maps, support for additional IR, and a clear mutation
policy. Interprocedural information is currently scoped to one call to
`compile_graph`. WAIT and CAPTURE use the same persistent dispatcher on a
miss. The analyzer does not yet choose between coroutine and persistent
backends.

An initial run overflowed Python's recursion limit for mutual recursion. The
ordinary expander saw earlier VM closures as non-trampolined Python callables
and elided a tail transfer. Restoring global tail positions before retaining
the stock function fixed the cycle. Regression tests include 100,000 mutual
tail calls, a rebound peer, and a wait propagating through recursive callers.

## Timings

Main is pinned to `f3885a90cea59b21d2241563d61a6782ba2ad3b7`. Each
variant ran in a separate process using the same Python executable, with
three rotated process orders, warmup, and three checked samples per process.
Times exclude compilation. Lexical uses the preceding local selector with
the current shared dispatcher. Graph adds the guarded optimization. The
3.14 run overlapped a separate regression suite on the shared host. Small
differences are noisy. Raw samples are in [3.12](results/effects.json) and
[3.14](results/effects-py314.json). The final guard and parameterize adapters
were added after these timing runs. These workloads do not exercise those
two forms.

### CPython 3.12.16 medians, milliseconds

| Workload | Main | Lexical | Graph | Graph / main |
|---|---:|---:|---:|---:|
| fib | 8.39 | 768.15 | 8.78 | 1.05× |
| mutual | 29.92 | 149.08 | 30.47 | 1.02× |
| selftail | 18.45 | 621.80 | 16.90 | 0.92× |
| callbacks | 3.03 | 25.60 | 30.89 | 10.19× |
| mapfold | 21.84 | 427.29 | 451.15 | 20.66× |
| mandelbrot | 5.02 | 10.36 | 4.71 | 0.94× |

### CPython 3.14.11 medians, milliseconds

| Workload | Main | Lexical | Graph | Graph / main |
|---|---:|---:|---:|---:|
| fib | 10.35 | 948.61 | 11.59 | 1.12× |
| mutual | 44.56 | 203.81 | 44.68 | 1.00× |
| selftail | 21.75 | 651.05 | 23.18 | 1.07× |
| callbacks | 3.99 | 30.85 | 39.00 | 9.78× |
| mapfold | 28.78 | 546.64 | 581.98 | 20.22× |
| mandelbrot | 5.79 | 14.97 | 5.72 | 0.99× |

Arithmetic recursion and the nested Mandelbrot loops recover most of the
earlier overhead. List-heavy higher-order code still pays heavily. The
graph cannot prove the safety of the list operations, the callback-producing
closure in mapfold, or the mutable callback accumulator. Using this selector
as a global default would regress ordinary applications.

## Context variables and SRFI 290

The private ContextParameter uses one ContextVar per parameter and writes
values directly. A child task inherits parameter values without sharing
mutable binding cells. Values such as Scheme pairs are still shared. The
ordinary mechanism snapshots active bindings and installs fresh cells for
each scheduler turn. The benchmark creates a real SRFI eager task, reads
the last parameter and awaits the result. It includes installing and
restoring the outer bindings. Five rotated batches of 500 operations use
the same Scheme source and future record. Context uses the bare outer
driver because the context already supplies dynamic state. The child still
runs the task adapter with empty regular bindings. The numbers characterize
that combination, not the cost of a single ContextVar lookup.

| Python | Active bindings | Snapshot µs | Context µs |
|---|---:|---:|---:|
| 3.12 | 1 | 77.43 | 69.85 |
| 3.12 | 16 | 92.80 | 62.40 |
| 3.12 | 64 | 179.67 | 93.44 |
| 3.14 | 1 | 66.62 | 55.69 |
| 3.14 | 16 | 109.29 | 69.97 |
| 3.14 | 64 | 197.46 | 88.05 |

[Python context copies](https://docs.python.org/3/library/contextvars.html)
are shallow. Putting the existing mutable cell stack into a context variable
would still share it across tasks. The private parameterize adapter converts
bindings on entry and uses wind transitions to restore the saved values
when a continuation returns. Tests cover child snapshots, mutations,
cancellation and repeated re-entry. The adapter only accepts experimental
parameters. Interoperability with regular thread-local parameters, converters
that can suspend, cross-task reinstatement, and retained contexts need
further work. No production parameter implementation changed.

## R7RS control audit

[Report sections 6.10 and 6.11](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-8.html)
require continuations that remain usable after return, abandon the current
continuation when invoked, and transfer across dynamic extents in order.

| Case | Experimental result |
|---|---|
| Repeated invocation after return, zero/multiple values, shared lexical locations | Covered within the selected entry |
| Nonlocal exit and re-entry through nested winds and mapped callbacks | Covered by persistent and compiled tests |
| Exception or cancellation during a wait | Aborts the one-shot token, exits wind extents inside out and runs cleanup |
| Error raised by an after thunk | Outer cleanup still runs, with the replacement failure |
| Scheme guard | Selected guard receives the original failure after cleanup. Unmatched nested guards propagate and a saved continuation reinstates the guard |
| Parameterize after a jump | Covered for private context parameters |
| Arbitrary with-exception-handler and raise-continuable | General resumable handler stacks are unsupported |
| Direct or foreign callers, top-level continuations between forms, cross-task jumps | Outside the current machine delimiter |

One-shot wait delivery and reusable Scheme capture remain separate. The
scheduler owns a single notification for each wait. A Scheme continuation
may still revisit code leading to a new wait. Full R7RS conformance would
also require reinstating every intervening Scheme caller and its dynamic
environment. The prototype cannot reconstruct arbitrary Python frames or
clone a browser JSPI stack. Repeated failures in cleanup can use additional
Python recursion. Exceptional control through opaque Python calls and
user-level handler semantics remain incomplete. Do not advertise general
call/cc support based on these tests.

## Hosts and reproduction

The companion Reactive experiment runs selected button bodies on Qt's
own event loop. It uses queued delivery and a separate context per
invocation. Desktop asyncio continues to use the existing private task
adapter. Browser JSPI remains the existing one-shot backend. No browser
behavior was changed or measured.

Run from this checkout with main in a sibling worktree. Use separate
build directories for concurrent Python versions.

```sh
uv run python -m unittest discover -s tests -p 'test_*cps_experiment.py'
uv run python -m experiments.benchmark_effects ../ocotillo-main
make test
```
