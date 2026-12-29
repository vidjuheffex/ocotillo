# Shared CPS experiment

Run `python -m benchmarks.shared_cps.compare` from the checkout. No command
line switch changes the installed Scheme compiler. This is an experiment
with a private entry point for closed, trusted definitions.

The shared pass in `ocotillo/lang/cps.py` uses binding identities and
resolved primitive names. It keeps connected definitions together and
checks whether a continuation is only called during the receiver's extent,
including a literal callback to the known synchronous for-each. Calls in the
selected graph take an explicit return point. The graph represents operand
order, branches, stores and tail transfers independently of a host language.

The Python prototype uses the stock compiler to load definitions once, then
replaces selected procedure entries with generated Python blocks. Administrative
joins become assignments. Return points use reusable closures or immutable
frames that retain evaluated operands. Calling from Python starts a fresh trampoline.
A saved continuation can be invoked again after the original entry returned.

## Guarded direct calls

The shared pass computes a closed set of procedures safe to run with
nonnegative exact integer arguments. It tracks lower bounds through branches,
lets, addition and subtraction by constants. Every reachable global call must
satisfy the callee's argument contract. An unproven procedure is removed,
then its callers are reconsidered until the set stops changing. Named loops
discard the bounds of their initial values on entry to the body.

The Python entry checks argument types and signs. Passing this guard permits
ordinary calls through a private namespace containing only the proven group
as specialized definitions. Re-emitting plain function declarations there
preserves CPython 3.14 call specialization. No initializer, decorator or
default argument runs twice. If a pure region reaches Python's recursion
limit it can restart in CPS because the accepted paths exclude effects,
mutable reads and unknown calls. Negative or unproven inputs use CPS from
the beginning. One procedure can therefore support both kinds of call.

CPS blocks forward immutable temporaries directly and skip generic invocation
for known fixed entries. Mutable reads still occur in operand order. Set
`regions=False` on `compile_module` to disable the guard and test the same
control graph on the persistent path.

## Persistent return frames

For a join that immediately applies a binary primitive to an evaluated left
operand and a returned right operand, the Python emitter stores the operator,
left value and parent in an immutable tuple. The driver walks this chain using
a local cursor. Each invocation starts at the saved head. Other joins still
use generated closures. Saved continuations deliver zero or more values to their original consumer.

### Dynamic extents

The driver creates dynamic state on demand. Captures retain a path of wind,
parameter and handler frames. The shared pass compares frame identities.
A transfer exits the old suffix inside out and enters the new suffix outside
in. Wind hooks run outside their own frame and can transfer control again.
Re-entry reuses the parameter cells, preserving assignments across visits.
Each driver keeps its own restoration tokens for the calling environment.
Handlers are masked while handling a raise. Guard clauses run after unwinding
to the guard's parent.

Known non-tail calls can enter the next block directly up to 24 levels.
Their continuations are already explicit, so no stack reconstruction or
replay is needed. The trampoline handles deeper calls and all tail calls.
Use `compact=False` to compare against closure-based joins and ordinary
dispatch on the same runtime.

## Measured cost

Linux x86-64, CPython 3.14.11, CPU 4, three processes. Each process alternated
stock and experimental runs, checked four warmups per variant, and measured
24 paired calls. The table gives the median of three process medians of
selected time divided by stock time. Mixed appends an unrelated capturing
procedure to both variants. See [individual results](results.txt) for separate
load times and run medians. Load includes compiler construction, bootstrap,
compilation and initializers. Small timing differences can reflect host noise.

| Workload | Alone | Mixed |
| --- | ---: | ---: |
| Fibonacci | 1.026 | 1.069 |
| Self tail calls | 1.002 | 0.996 |
| Sieve | 1.037 | 1.001 |
| Closures | 1.006 | 0.948 |
| Callbacks | 0.961 | 1.026 |
| Map and fold | 1.061 | 0.979 |
| Escape-only search | 1.044 | 1.040 |

Standalone Fibonacci, sieve and map/fold exceeded 2%. Mixed Fibonacci
exceeded 5%. Escape-only search stayed within 10%. All fourteen direct
run procedures had equal Python code objects to stock. Scheduling effects
and host variability remain possible. These measurements exclude load time.

Three more processes using [process CPU time](cpu.txt) instead of wall
time missed the standalone budget for self tail calls (1.033), closures
(1.021) and map/fold (1.067). Mixed and escape-only stayed within budget.
Map/fold merits a controlled follow-up before enabling this by default.
Repeat three times on the same CPU with

```sh
taskset -c 4 python3.14 -c 'import time, benchmarks.shared_cps.compare as b; b.perf_counter_ns=time.process_time_ns; b.main()'
```

The cold probe never takes the capture branch. With guards it measures
0.954 times stock. Forcing CPS costs 6.73 times stock. A shallow resume took
0.91 microseconds. A resume that reinstalls a parameter and handler, runs
both wind hooks and handles a continuable raise took 31.86 microseconds.
The latter includes the Scheme work and has no stock multi-shot equivalent.

### Actual recursive capture

The walk increments a counter on every visit, saves a continuation at zero,
then completes all pending additions. The resume probe invokes that saved
continuation repeatedly. It checks that the counter does not advance.
Stock Python cannot perform this re-entry. Both columns use persistent CPS.
Each process alternates 24 timed pairs of 200 calls after two warmup pairs.
Times are microseconds per operation, with ratios from paired samples.

| Operation | Depth | Closure CPS | Compact CPS | Ratio |
| --- | ---: | ---: | ---: | ---: |
| Walk and capture | 12 | 8.98 | 4.69 | 0.553 |
| Resume | 12 | 1.84 | 0.79 | 0.383 |
| Walk and capture | 100 | 59.66 | 29.02 | 0.481 |
| Resume | 100 | 20.12 | 6.45 | 0.343 |

## Boundaries

Use closed definitions in the implicit (scheme base) environment. Initializers
and parameter converters must be direct and cannot capture or cache a selected
procedure. No external rebinding, mutable data that hides callable references,
dynamic loading or arbitrary higher-order host calls. Only a subset of
primitives and expanded forms is supported. Tests cover rest arguments,
call-with-values, let-values, dynamic-wind, parameterize, guard and handlers.

A Python entry delimits capture. Only dynamic scopes established in the
selected graph travel with the continuation. Host frames, ambient Python
state and scheduler integration remain out of scope. JavaScript has not
been ported to this graph. Keep both public targets escape-only until
common semantics and performance have been validated.
