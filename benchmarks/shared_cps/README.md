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

### Recursive calls with a pending binary operation

After lowering, `cps.fold_loops` recognizes a self call or two mutually
recursive procedures where each recursive return applies the same binary
operation to an already evaluated left operand. Each part of the loop has
one eligible edge. The shared graph says when to push an operand, finish
normally, or preserve the pending operands and leave the loop for ordinary
CPS. For example, subtracting on return computes `a - (b - (c - x))` in its
original order. The pass never assumes associativity.

Python emits a loop with a private list. On ordinary completion it consumes
the list in reverse order. Before control can escape it freezes the operands
in a tuple linked to the original return point. Resuming uses a fresh cursor.
The optimization preserves one operand per outstanding call, so space is
still linear in the number of pending operations.

The pass requires fixed bindings and checks arity. It excludes rest
parameters, assigned parameters and mixed operators within a cycle. A
closure, unknown call or complex join ends the loop before that expression
runs. Inlining at most one sibling bounds code duplication. Use `loops=False`
to isolate the effect with compact frames still enabled. `regions=False`
continues to disable the direct-region guard independently.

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

Linux x86-64, CPython 3.14.11, CPU 4. Ratios are medians of three process
medians of paired samples. [Current results and profiles](loops.txt)
include both the standard comparison and the additional controls. For
history see [5fe6b12](optimized.txt) and the [wall](results.txt) and
[CPU](cpu.txt) measurements at b6f298a.

### Standard comparison

Stock and experimental execution alternate, with four warmups and 24
measured pairs per process. Ratios divide selected time by stock time
and exclude module load. Mixed appends an unrelated capturing procedure
to both variants. Budgets remain **+2% standalone, +5% mixed and +10%
escape-only**. Bold entries exceed their budget.

| Workload | Alone | Mixed |
| --- | ---: | ---: |
| Fibonacci | 0.9862 | 0.9843 |
| Self tail calls | 0.9476 | **1.0659** |
| Sieve | 0.9736 | **1.0728** |
| Closures | 0.9875 | 0.9996 |
| Callbacks | **1.0774** | **1.0911** |
| Map and fold | 0.9817 | 0.9886 |
| Escape-only search | 0.9833 | 0.9422 |

The guarded recursive workload measured 1.0048× stock. Forcing CPS on
the same workload measured 2.8022× stock, previously 5.9181×. This
workload does 500 depth-12 walks and never takes its capture branch.
A shallow resume measured 1.01 µs. Re-entry through a parameter, wind
hooks and a continuable raise took 14.55 µs, including the Scheme work.

### Isolating loop formation

The paired experiment disables direct regions in both variants. The only
difference is `loops=False` versus `loops=True`. It checks the value and
visit counter after each batch. Walk captures at depth zero. Resume
invokes the same saved continuation repeatedly without replaying the walk.
Columns show median microseconds. The last column uses individual paired
ratios, which can differ from dividing the two time columns.

| Workload | Compact CPS | With loops | Paired ratio |
| --- | ---: | ---: | ---: |
| Forced recursion | 1,404.59 | 833.04 | 0.5882 |
| Walk and capture, depth 12 | 4.02 | 4.80 | 0.9983 |
| Resume, depth 12 | 0.64 | 0.52 | 0.7768 |
| Walk and capture, depth 100 | 26.08 | 19.04 | 0.6598 |
| Resume, depth 100 | 6.14 | 1.99 | 0.4079 |

The shallow walk was inconclusive. Process-level ratios ranged from
0.8671 to 1.1056. The forced workload and depth-100 resumes improved in
all three processes. In the separate cProfile run, generated `f0` calls
fell from 6,501 to 501 per forced workload. The 6,000 replaced calls
became list appends. The driver still dispatches the outer loop and
its joins.

At depth 10,000, median traced allocations still live after capture fell
from 1,022,936 to 391,320 bytes. Peak traced memory fell from 1,023,256
to 476,576 bytes. Tracing starts after compilation and stops before
checking re-entry. These figures include operands and the returned value,
and exclude allocations made before tracing.

### Direct-path controls

The focused suite checks code equality for direct procedure bodies and
their trampoline wrappers in all 14 configurations. The four misses
above did not reproduce in a separate controlled run. This leaves the
standard budget checks open. Repeat on a quiet host before claiming
a 2% margin.

For each affected workload, the diagnostic measures two stock copies,
one experimental copy and the mixed pair. Each of 40 blocks shuffles
the five variants and then mirrors that order. Both clocks measure the
same calls with GC enabled. The table shows wall ratios.

| Workload | Stock / stock | Alone | Mixed |
| --- | ---: | ---: | ---: |
| Callbacks | 0.9993 | 0.9951 | 0.9851 |
| Sieve | 0.9927 | 1.0016 | 0.9993 |
| Self tail calls | 1.0155 | 1.0098 | 1.0059 |

Earlier map/fold misses also varied across runs, including between two
stock copies. The default map/fold diagnostic additionally runs with GC
disabled to help identify collection effects.

### Reproduction

Run from the updated checkout, substituting an available CPU for 4.
Profiling and allocation tracing are separate from the timed samples.

```sh
for i in 1 2 3; do
    taskset -c 4 python3.14 -m benchmarks.shared_cps.fold_loops
    taskset -c 4 python3.14 -m benchmarks.shared_cps.compare
    taskset -c 4 python3.14 - <<'PYTHON'
from benchmarks.shared_cps.mapfold import compare
for name in ("callbacks", "sieve", "selftail"):
    compare(workload=name, gc_modes=(True,))
PYTHON
done
taskset -c 4 python3.14 -m benchmarks.shared_cps.profile_cps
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
