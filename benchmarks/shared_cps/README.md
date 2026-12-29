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
An escaping named-let tag can retain a receiver just as a lambda can. Only
a tag proven to be a loop gets the ordinary loop treatment in that analysis.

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
parameter and handler frames. Each invocation adds one immutable link.
The shared transition planner finds the common ancestor by identity and
records only the entries needed. The driver exits inside out and enters
outside in. Normal returns pop one link. Wind hooks run outside their own
frame and can save the remaining work or transfer control again.
A captured hook retains an immutable sequence and cursor, never the driver.
Planning takes time proportional to the number of changed scopes. This
does not bound the cost of hooks or copying the host's handler stack.
Re-entry reuses the parameter cells, preserving assignments across visits.
Each driver keeps its own restoration tokens for the calling environment.
Handlers are masked while handling a raise. Guard clauses run after unwinding
to the guard's parent.

Known non-tail calls can enter the next block directly up to 24 levels.
Their continuations are already explicit, so no stack reconstruction or
replay is needed. The trampoline handles deeper calls and all tail calls.
Use `compact=False` to compare against closure-based joins and ordinary
dispatch on the same runtime.

## Shared transformation review

The JavaScript experiment in #183 restarts emission in CPS across libraries
when it encounters call/cc. Its javascript_control.py independently lowers
branches, sequences, procedure calls, assignments and top-level definitions.
The two passes agree on left-to-right operand evaluation and binding a
branch's return point once. There are three integration requirements.

1. Resolve primitive bindings at link time, including renamed imports and
   shadowing. The shared pass now represents known captures as `Capture`,
   and calls a producer with a `Receive` continuation for call-with-values.
   This evaluates both operands once before starting the producer and passes
   all results to the consumer with the original return point. Macro helpers
   such as parameterize become `Control` operations. Unresolved host references
   fail lowering. Indirect calls still need runtime dispatch by identity.
2. Adapt the JS module linker before replacing its lowering. Python currently
   selects connected groups of closed procedure definitions after direct
   initialization. JS also handles top-level expressions and library stores.
   Those entry points need explicit initialization and result continuations.
   Imported calls with unknown effects cannot be assumed to be direct.
3. Use the transition planner as a reference for JS transfer order. The
   generated program must run independently of Python. Implement JS-specific
   cells, packet delivery, handler installation and trampoline operations.
   Compare observable hook order, repeated captures, assignments, arity and
   exceptional exits on both runtimes before exposing persistent continuations.

## Measured cost

Linux x86-64, CPython 3.14.11, CPU 4. Each figure is the median of three
process medians. See [timings, controls and profiles](optimized.txt).
The earlier [wall](results.txt) and [CPU](cpu.txt) runs used b6f298a.

The standard comparison alternates stock and experimental execution,
checks four warmups and measures 24 paired calls per process. Ratios
are selected time divided by stock time, excluding module load. Mixed
appends an unrelated capturing procedure to both variants. The budgets
remain **+2% standalone, +5% mixed and +10% escape-only**.

| Workload | Alone | Mixed |
| --- | ---: | ---: |
| Fibonacci | 1.0045 | 1.0064 |
| Self tail calls | 0.9678 | 0.9180 |
| Sieve | 0.9947 | 1.0160 |
| Closures | **1.0209** | 1.0461 |
| Callbacks | 0.8489 | 0.8559 |
| Map and fold | 1.0121 | 1.0449 |
| Escape-only search | 1.0016 | 1.0111 |

Standalone closures missed by 0.09 percentage points. All mixed and
escape-only medians passed. The focused tests verify equal stock code
objects for direct Scheme bodies, including wrapped procedures, in all
14 cases. Equal code does not establish a timing guarantee.

### Map/fold investigation

On b6f298a the earlier standalone ratios were 1.061 wall and 1.067 CPU.
The additional diagnostic compiles two stock copies, an experimental copy,
and the mixed pair. Each of 40 blocks shuffles the five procedures, then
runs them again in reverse order. Both clocks measure the same calls.
The table shows wall ratios. GC-off is diagnostic only.

| Version | GC | Stock / stock | Alone | Mixed |
| --- | --- | ---: | ---: | ---: |
| b6f298a | on | 1.0736 | 0.9723 | 0.9377 |
| b6f298a | off | 1.0147 | 1.0148 | 0.9818 |
| Updated | on | 0.9741 | 0.9740 | 0.9672 |
| Updated | off | 0.9997 | 0.9865 | 1.0078 |

Even the two stock copies differed by more than the budget. Collections
were closely balanced (1,520–1,522 per variant for 80 timed calls).
Disabling GC reduced the spread in several runs. The earlier penalty
did not reproduce consistently, including on the original code. No
map/fold runtime change is justified by these data. Repeat on a quiet,
dedicated host before claiming a 2% margin. Keep the standard comparison
as the gate.

### Forced CPS and dynamic restoration

The guarded cold recursion probe measured 1.0134× stock. Forcing the
persistent path measured 5.9181× versus the earlier 6.73×. The workload
does 500 depth-12 walks without taking the capture branch. Each addition
used to call operator.add through a saved frame. The driver now performs
that addition inline, with other operators still dispatched normally.
Generated calls pass segment depth positionally, and use constants for
small exact integers and prebound frame operators.

Separate profiling runs alternate checkouts and time **without** cProfile.
The instrumented phase counts calls and ranks self time separately. Raw
entries are summed before grouping because generated functions can have
the same name and line number. Each forced invocation dropped from 13,505
to 7,505 profiled calls. The 6,501 generated procedure entries and driver
still dominate. A dynamic resume dropped from 159 to 120 calls, including
one path plan instead of seven prefix scans.

| Uninstrumented probe (µs) | b6f298a | Updated |
| --- | ---: | ---: |
| Stock cold recursion | 360.54 | 360.83 |
| Forced cold recursion | 1,913.12 | 1,465.14 |
| Parameter, wind and continuable raise | 22.84 | 15.25 |
| Resume through 8 winds | 53.07 | 19.87 |
| Resume through 64 winds | 690.55 | 184.73 |
| Resume through 256 winds | 7,654.02 | 595.84 |

The dynamic probe includes Scheme work and checks the caller's parameter
after resuming. The wind probes count both hooks on every visit. Absolute
timings vary across processes. The standard comparison separately measured
1.15 µs for a shallow saved location and 15.78 µs for dynamic re-entry.

### Actual recursive capture

The walk saves a continuation at zero and completes pending additions.
Each resume checks that the visit counter stays fixed. Both implementations
use persistent CPS. Each process alternates 24 timed pairs of 200 calls
after two warmup pairs. Times are microseconds per operation.

| Operation | Depth | Closure CPS | Compact CPS | Paired ratio |
| --- | ---: | ---: | ---: | ---: |
| Walk and capture | 12 | 11.98 | 5.37 | 0.469 |
| Resume | 12 | 2.73 | 0.72 | 0.370 |
| Walk and capture | 100 | 85.19 | 34.82 | 0.395 |
| Resume | 100 | 23.20 | 8.23 | 0.352 |

### Reproduction

Run from the updated checkout. Set BASE to a checkout of b6f298a.
Use an available CPU in place of 4 if necessary. Each diagnostic script
loads the compiler and standard workloads from the chosen checkout.

```sh
for i in 1 2 3; do
    taskset -c 4 python3.14 -m benchmarks.shared_cps.compare
    for root in "$BASE" "$PWD"; do
        PYTHONPATH="$root" taskset -c 4 python3.14 benchmarks/shared_cps/mapfold.py
        PYTHONPATH="$root" taskset -c 4 python3.14 benchmarks/shared_cps/profile_cps.py
    done
done
```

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
