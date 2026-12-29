# Shared CPS experiment

Run `python -m benchmarks.shared_cps.compare` from the checkout. Use trusted
source for both backends. Python scripts and the REPL use selective CPS by
default. Pass `--escape-only` to restrict captures to their dynamic extent.
Python callers can pass `persistent=False` to `Session`, `load`, `eval` or
`Compiler.evaluate_source` or `Compiler.run`.

## Compilation budget

Run `python -m benchmarks.shared_cps.compilation` for the quick check.
For the recorded comparison use
`python -c 'from benchmarks.shared_cps.compilation import compare; raise SystemExit(bool(compare(96)))'`.
Each pair uses the same text and alternates which compiler runs first.
The metric is the median paired increase in process CPU milliseconds on a
warmed interpreter. Both paths start after the same base import. They include
reading, expansion, Python compilation, top-level initialization and, for
`emit`, producing reusable Python source. These are small fixtures, so the
absolute allowance covers fixed selection and emission costs.

- Per standalone fixture allow the greater of 20% of direct time and 0.5 ms.
- For the mixed fixture allow another 1 ms for its added capturing procedure.
- A valid warm callback-library import must perform zero Scheme compilations.
  The integration test fails if the loader invokes the compiler again.

[Recorded results](compilation.txt) include the early misses and the
96-pair run after indexing expanded forms once. All 28 configurations passed
that run. These limits apply to the seven benchmark fixtures. A full cold
build of the bundled libraries and interpreter startup are separate costs.

Run `python -m benchmarks.shared_cps.imports` to compare a forced cache miss
and a second import in a fresh session, with the base library loaded. The
script verifies that both sessions can resume twice. With the same script
at a8cfee8 and on this revision, the median repeated import decreased from
3.13 ms to 1.18 ms. The forced miss took about 3.35 ms on both revisions.

The two 240-block execution checks in the same log also passed the
unchanged +2%, +5% and +10% budgets. In the second run the largest median
increases were +0.72% standalone and +1.17% mixed. Escape-only call/cc was
within 0.3% of direct execution. Stock against stock varied by as much as
11.38% for callbacks, so small differences are inconclusive.

## Original default-mode measurements

[Raw CPython 3.14.11 results](default.txt) include the short comparison and
120 mirrored blocks per workload on one pinned core with GC enabled. The
harness checks code object equality including wrapped bodies. The limits
remain +2% standalone, +5% mixed and +10% for escape-only call/cc.

A fresh 240-block run of all seven workloads through the default
evaluator met all three limits. The largest paired wall-time increases
were +1.61% standalone (sieve), +2.64% mixed (mapfold) and +0.16% for
escape-only (mixed call/cc). Stock against stock ranged from −5.58% to
+1.35%. The timings cannot establish sub-percent differences.

The short run exceeded the limits for standalone self-tail recursion and
mixed Fibonacci. In mirrored blocks the largest standalone regression was
closures (+3.87%, stock against stock +2.39%). Repeating closures for 480
blocks gave +0.66% standalone, +1.36% mixed and −0.31% stock against stock.
The other six workloads met their limits over 120 blocks. These timings
measure execution after loading. Source loading costs more and actual
capturing recursion is slower than direct recursion.

## Trying a persistent computation

The existing Python compiler can evaluate a source as one persistent
computation. This includes its initialization expressions. Subsequent
evaluations on the same compiler retain the module's bindings.

```python
from ocotillo.lang.module import Compiler

compiler = Compiler()
result = compiler.evaluate_source("""
    (import (scheme base))
    (define saved #f)
    (+ 100 (call/cc (lambda (k) (set! saved k) 0)))
""", "demo.scm")
assert result == 100
assert compiler.evaluate_source("(saved 42)", "next.scm") == 142
assert compiler.env["saved"](3) == 103
```

Pass `library_path=[...]` on the first persistent evaluation to add
source roots. A compiler's registry owns its application libraries.
The normal expander and import planner resolve aliases, re-exports and
private macro references. A source library initializes once per registry.
Its live entries stay out of the disk cache. Bundled source libraries
initialize in direct mode. When a direct Scheme procedure receives a CPS
callback, the driver can compile its retained body in the original module.
The caller keeps the pending computation across that call.

The public evaluator selects after expansion, before executing the selected
initializers. It emits ordinary units through the stock emitter and gives
capturing forms an explicit continuation for the remaining units. A jump
can revisit a suffix without re-running earlier initializers. A plain group
of definitions can use the same guarded integer specialization as the
benchmark harness. Rebinding a member invalidates that fast path.

Run `make test` for the default, including the bounded multi-shot check
and six SRFI 225 fold re-entry groups. Run
`uv run python -m ocotillo.test --escape-only` for the previous behavior.

## Python callbacks and cooperative tasks

A synchronous Python function can take a Scheme callback, return a value
or throw an exception. A jump that would need to reconstruct a Python
frame raises `ContinuationError`. A saved continuation can be called again
after its original outer Python entry returns on the same thread and task.
Captures inside a foreign callback stay inside that callback.

For SRFI 290 waits the CPS driver yields a request to the existing cooperative
scheduler. The scheduler parks once per wait and restores the task's state
on resumption. A parked computation retains its parameter cells and handlers.
Parking alone never runs wind hooks. A jump within the task may revisit a
wait, which observes the future's current state. It cannot restart a completed
task, duplicate a pending registration or transfer to a sibling task. A
pending wait inside a synchronous Python callback remains an error.
Cancellation exits winds and withdraws the outstanding registration.

## Selection and lowering

The shared pass in `ocotillo/lang/cps.py` uses binding identities and
resolved primitive names. It keeps connected definitions together and
checks whether a continuation is only called during the receiver's extent,
including a literal callback to the known synchronous for-each. Calls in the
selected graph take an explicit return point. The graph represents operand
order, branches, stores and tail transfers independently of a host language.
An escaping named-let tag can retain a receiver just as a lambda can. Only
a tag proven to be a loop gets the ordinary loop treatment in that analysis.

The private `compile_module` harness loads direct initializers once and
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
to disable both loop optimizations with compact frames still enabled.
`regions=False` disables the direct-region guard independently.

### Named loops and immediate returns

The shared pass recognizes tail-only named lets with unassigned parameters.
A `Repeat` updates all loop arguments simultaneously. A `LoopCall` keeps
the original CPS call alongside a straight-line path back to the loop.
It applies to a fixed procedure when its return point leads directly to
the next iteration. Creating a closure, capturing a continuation or
calling an unknown procedure ends the optimized path.

Python creates one return closure per reached call site in each activation.
The callee returns a trampoline step. When the step targets that exact
closure, the caller consumes the result locally and continues. The driver
has not run yet, so no capture has seen the closure. Any other step leaves
the activation immediately. Its locals now remain available to the original
return point, even if it is resumed repeatedly. The next iteration after a
transfer runs in a fresh activation. The existing native depth limit still
forces a trampoline step at the boundary.

Use `outer=False` to retain the inner fold optimization and disable only
this named-loop transformation.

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

## Shared transformation and R7RS audit

The [JavaScript emitter](../../docs/javascript-experiment.md) from #183
now renders the same `cps.lower` graph as Python. `lower_program` places
initializers and the result in one continuation. The private Python
`evaluate_program` entry and the JavaScript linker use it. Python's
`compile_module` still selects connected groups of definitions. JavaScript
switches the whole linked program to CPS when a resolved control binding
requires it. No Scheme library can reconstruct pending operands, assignments
and return points after the host stack has unwound. That is why the
compiler owns this transformation.

Both targets consume `Capture`, `Receive`, transfers, branches, stores and
joins. The linkers resolve bindings after import modifiers and shadowing.
Core syntax can introduce internal control references. The Python driver
uses host restoration tokens. Generated JS uses a linked dynamic path with
its own cells and handler links. The JS runtime implements the same transfer
order as `cps.transition` without a Python dependency. The optional Python
loop optimizations are separate from the common graph.

Run `python -m unittest discover -s tests -p 'test_cps_parity.py'` with
Node installed. SRFI 64 checks each backend against explicit expected
results. The same 55 Scheme inputs run through Python source evaluation, generated
Python in a fresh namespace, and Node, including 46 expression cases that also run through the forced procedure harness.
The audit uses the [pinned R7RS report](../../docgen/sources/r7rs.zip).

| Report | Observations checked |
| --- | --- |
| §6.10, control | Repeated invocation abandons the caller, preserves mutable locations and delivers zero or multiple results to the original consumer. Tail transfers stay stack bounded. |
| §6.10, dynamic-wind | Sibling jumps retain the common ancestor. Hooks run in exit and entry order. Captures within hooks retain the remaining work. |
| §4.2.6, dynamic bindings | Conversion runs at binding creation. Transfers restore cells without reconversion. Conversion can itself capture. Mutation of a parameter via a setter is an Ocotillo extension. |
| §§4.2.7 and 6.11, exceptions | Handlers run at the raise site with their predecessor active. A matching guard runs outside the body. An unmatched guard re-raises continuably in the original environment, even for an initial non-continuable raise. |
| §§4.2.5 and 6.10, promises | Re-entering a delayed computation keeps the memoized result and restores the caller’s dynamic parameter binding. |
| §6.10, higher-order calls | Apply splices the proper-list elements. Iteration preserves the callback's return point. The map example checks Ocotillo's chosen traversal order, which the report leaves unspecified. |

The tests cover this intersection of the two implementations. They do
not establish full R7RS conformance. The suite checks missing and extra
arguments, value consumer mismatches, invalid pair operands, vector and
string bounds, and cleanup after an exception. Exact diagnostic strings
and host-specific failures can differ. Run `tests/test_cps_integration.py`
for module isolation, library initialization boundaries, SRFI 158 generator
escapes, callback, cancellation and suspension tests. The CLI tests remove the
Scheme sources and the cache before invoking a prebuilt callback across two
libraries. See
`tests/test_javascript.py` for the standalone JS emitter.

## Public evaluator measurements

The standalone and mixed pairs in `compare.py` and `mapfold.py` now use
`Compiler.evaluate_source(..., persistent=True)`. The guarded recursion
and saved-return probes in `compare.py` also use this entry. Forced
recursion and the frame comparison use the private compiler to disable
individual optimizations. Loading and steady-state execution are timed
separately. Code-object comparisons cover both wrappers and underlying
procedure bodies for every direct workload.

Run the longer control with GC enabled. The two stock copies quantify
ordinary variation. Pair each experimental copy with its corresponding
stock program, including the extra capturing definition in both mixed
programs. Use an available CPU in place of 4.

```sh
taskset -c 4 python -m benchmarks.shared_cps.compare
taskset -c 4 python - <<'PYTHON'
from benchmarks.shared_cps.mapfold import compare
for name in ("fib", "selftail", "sieve", "closures", "callbacks", "mapfold", "callcc"):
    compare(blocks=120, workload=name, gc_modes=(True,))
PYTHON
```

[Raw runs on CPython 3.14.11, x86-64](public.txt) include two mirrored
runs and the shorter alternating comparisons. Each number below is the
median paired wall-time ratio to stock from the second 120-block run.
Both mirrored runs met the unchanged runtime targets of +2% standalone,
+5% mixed and +10% escape-only. All 14 variants retained identical Python
code objects for direct procedures and their wrappers.

| Workload | Stock / stock | Persistent / stock | Mixed / stock |
| --- | ---: | ---: | ---: |
| fib | 1.0090 | 1.0058 | 0.9923 |
| selftail | 1.0141 | 0.9969 | 0.9685 |
| sieve | 0.9819 | 0.9898 | 1.0065 |
| closures | 1.0055 | 1.0044 | 0.9980 |
| callbacks | 0.9774 | 0.9822 | 0.9907 |
| mapfold | 1.0008 | 0.9630 | 1.0094 |
| callcc | 1.0030 | 0.9964 | 1.0114 |

The shorter comparisons remain noisy. The last one showed +12.73% for
mixed self-tail recursion, +5.15% for mixed closures and +5.67% for
standalone mapfold. None repeated in the longer controlled comparison.
The stock controls and wide quartiles limit the precision of any claim
about a 2% margin on this host. Source loading costs more in persistent
mode. The runtime targets exclude compilation, import time and work that
actually uses a reusable continuation.

The local SRFI 64 run on Python 3.14.11 passed 101,605 assertions with
90 skips in persistent mode. The escape-only runner passed 101,563 with 96 skips.
The difference comes from enabling the six SRFI 225 fold groups. Both
runs had zero failures.

## Earlier integration measurements

[Three CPython 3.14.11 runs](integration.txt) used CPU 4 while the local suite
ran on CPUs 0–3. That comparison targeted selective modules. It did
not measure whole-source `persistent=True` evaluation or the JavaScript
runtime. The targets remain +2% standalone, +5% mixed and +10% escape-only.

Three wall-time medians exceeded their budgets. Standalone Fibonacci
measured +2.67%, mixed closures +5.05% and mixed callbacks +7.22%.
The test for direct workloads still compares the stock wrappers and
procedure bodies with all 14 variants. The results establish code
equality but cannot resolve a 2% timing difference on this host.

Guarded recursion measured 1.0295× stock and forced CPS measured 1.9767×.
A separate interleaved comparison of the shallow saved continuation
from `compare.CAPTURE` against dafd15d measured 1.33 µs before and
1.80 µs after adding thread, task and foreign-boundary checks. Each
measurement timed 25,000 invocations per batch, with 16 randomized
blocks repeated in reverse order. That cost applies to an actual
multi-shot return, outside the three direct-code budgets.

## Performance after the port

[Three fresh runs](parity.txt) of the standard Python comparison used CPU
4 while the local test suite ran on CPUs 0–3. The median paired ratios
for standalone closures were 0.9867, 1.0591 and 1.0714, with a median of
**1.0591**, above the 1.02 budget. All other medians met the thresholds
in this sample. Guarded recursion measured 0.9842× stock and forced CPS
1.9411×. These results vary across runs. Keep the original gates open
pending repeatable measurements on an idle host.

## Measured cost before the port

Linux x86-64, CPython 3.14.11, CPU 4. Ratios are medians of three process
medians of paired samples. [Outer loop results and profiles](outer.txt)
include both the standard comparison and the additional controls. For
history see [3a00fe6](loops.txt), [5fe6b12](optimized.txt) and the
[wall](results.txt) and [CPU](cpu.txt) measurements at b6f298a.

### Standard comparison

Stock and experimental execution alternate, with four warmups and 24
measured pairs per process. Ratios divide selected time by stock time
and exclude module load. Mixed appends an unrelated capturing procedure
to both variants. Budgets remain **+2% standalone, +5% mixed and +10%
escape-only**. Bold entries exceed their budget.

| Workload | Alone | Mixed |
| --- | ---: | ---: |
| Fibonacci | 1.0058 | **1.0503** |
| Self tail calls | 0.9524 | 1.0357 |
| Sieve | 0.9292 | 1.0016 |
| Closures | 0.9970 | 0.9760 |
| Callbacks | **1.1187** | **1.0633** |
| Map and fold | 0.9637 | 1.0342 |
| Escape-only search | 0.9769 | 1.0081 |

The guarded recursive workload measured 0.9646× stock. Forcing CPS on
the same workload measured 1.8939× stock, previously 2.8022×. This
workload does 500 depth-12 walks and never takes its capture branch.
A shallow resume measured 0.98 µs. Re-entry through a parameter, wind
hooks and a continuable raise took 13.73 µs, including the Scheme work.

### Isolating outer dispatch

The paired experiment keeps folds enabled and direct regions disabled,
varying only `outer`. Each process alternates 32 measured pairs of eight
calls after four warmup pairs. Each call runs 500 iterations. The
capture cases check two independent resumes and count visits in the
remaining suffix. The columns show median microseconds and the median
paired ratio. Individual pairs determine the ratio, so it can differ
from the quotient of the time columns.

| Case | Previous dispatch | Local returns | Paired ratio | Functions created |
| --- | ---: | ---: | ---: | ---: |
| Depth-12 walks, no capture | 780.61 | 571.14 | 0.6996 | 501 → 2 |
| Capture at index 250 | 331.84 | 135.36 | 0.3856 | 501 → 3 |
| Capture every iteration | 991.58 | 987.79 | 1.0418 | 501 → 501 |

A separate instruction trace counts executed `MAKE_FUNCTION` instructions
in `run` and its nested code. It excludes the callee and does not measure
total memory allocations. The no-capture case creates the named procedure
and one join. The profile shows one loop entry and zero join calls,
previously 501 entries and 500 join calls. The 500 inner calls still run.
With a capture on every iteration, no join can be reused. The paired
median was 4.18% slower, with process ratios from 0.9786 to 1.0705.

### Earlier inner-loop experiment at 3a00fe6

The original paired experiment disables direct regions and holds outer
dispatch constant. The harness now passes `outer=False` explicitly to
preserve that comparison. It checks the value and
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
became list appends. That revision still dispatched the outer loop and
its joins through the driver.

At depth 10,000, median traced allocations still live after capture fell
from 1,022,936 to 391,320 bytes. Peak traced memory fell from 1,023,256
to 476,576 bytes. Tracing starts after compilation and stops before
checking re-entry. These figures include operands and the returned value,
and exclude allocations made before tracing.

### Direct-path controls

The focused suite checks code equality for direct procedure bodies and
their trampoline wrappers in all 14 configurations. The three misses
above did not reproduce in a separate controlled run. This leaves the
standard budget checks open. Repeat on a quiet host before claiming
a 2% margin.

For each affected workload, the diagnostic measures two stock copies,
one experimental copy and the mixed pair. Each of 40 blocks shuffles
the five variants and then mirrors that order. Both clocks measure the
same calls with GC enabled. The table shows wall ratios.

| Workload | Stock / stock | Alone | Mixed |
| --- | ---: | ---: | ---: |
| Callbacks | 1.0017 | 0.9640 | 1.0296 |
| Fibonacci | 1.0128 | 1.0029 | 1.0024 |

Earlier map/fold misses also varied across runs, including between two
stock copies. The default map/fold diagnostic additionally runs with GC
disabled to help identify collection effects.

### Reproduction

Run from the updated checkout, substituting an available CPU for 4.
Profiling and instruction tracing are separate from the timed samples.

```sh
for i in 1 2 3; do
    taskset -c 4 python3.14 -m benchmarks.shared_cps.outer
    taskset -c 4 python3.14 -m benchmarks.shared_cps.compare
    taskset -c 4 python3.14 - <<'PYTHON'
from benchmarks.shared_cps.mapfold import compare
for name in ("callbacks", "fib"):
    compare(workload=name, gc_modes=(True,))
PYTHON
done
taskset -c 4 python3.14 -m benchmarks.shared_cps.profile_cps
```

## Boundaries

Generated Python and prebuilt libraries recreate their entries at import
time. Ordinary direct functions may have companion entries for callbacks.
Unsupported host expressions or extreme syntax nesting can prevent
emission of an optional companion. Long continuation chains are outlined
into separate driver steps. The Python expander supports procedural
transformers through its ordinary compile-time path.

In persistent mode Scheme `eval` and `load` share the active driver. The
last expression of `eval` gets the caller's return point. A loaded file's
remaining forms are expanded incrementally and reused on re-entry.
A successful library initialization publishes its Scheme instance before
an external caller may resume the saved suffix. Neither the import operation
nor the Python frame that performed it is replayed. A compiler must retain
the same registry across evaluations. `--show-python` retains direct execution.

Selected Scheme keyword procedures and mutable aliases of control
procedures are supported. Runtime traversals have explicit return points
for standard collection callbacks, `call-with-port` and several extensions,
including dictionary folds. A live escape can unwind through a supported
native traversal or an SRFI 158 caller waiting for its coroutine. Neither
operation makes arbitrary Python callbacks resumable. The private
`compile_module` benchmark harness still requires direct initializers.

## Optional callback code and Walk West

The size budget is **1.75× main** for the aggregate generated Python of
Walk West's world modules. This is a separate distribution cost. It includes
embedded callback payloads and excludes bytecode caches, game assets and
third-party libraries. Use two clean build directories, the same game
revision and identical imports. Run
`python -m benchmarks.shared_cps.size MAIN_DIR PR_DIR` from this checkout.
Empty inputs, differing module sets and excess bytes fail the check.

Direct definitions that only forward parameters to known data operations
or other such definitions need no optional entry. An indirect call, unknown
target or reassigned target prevents that proof. For remaining candidates
the emitter still lowers Scheme ahead of time. It stores compressed Python
source alongside the constants. The first resumable call compiles that
Python against the importing module and caches the entry. This trades some
first-call latency for smaller imports without requiring Scheme source.
Mandatory entries still compile with their containing module.

### Cloud comparison

Walk West 274b169, Bamboo 0.5.9, Ocotillo main dba518c, Linux CPython
3.14.11t with Panda3D 1.10.16 enabling the GIL. Loading the imports of
`tools/perf_walk.scm` produced 97 world modules, 6,899,425 bytes on main
and 10,335,991 bytes here (1.4981×). The earlier persistent output was
about 29.66 MB.

Two isolated runs per build of `tools/worldgen_mesh_benchmark.scm` used
seed 4242 on the same pinned CPU, main first then PR first. Each cell is
the median of five warm builds in process CPU milliseconds. The change
compares the two means of medians. With only two pairs these are diagnostic.

| Site | Main 1 | PR 1 | Main 2 | PR 2 | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Alpine | 3532.64 | 3475.20 | 3275.62 | 3494.81 | +2.38% |
| Plain | 70.87 | 61.23 | 58.52 | 64.69 | −2.68% |
| Gallery | 14.72 | 18.69 | 23.25 | 15.51 | −9.92% |
| Open ocean | 145.12 | 139.72 | 142.99 | 143.68 | −1.63% |
| Sea ice | 281.57 | 267.27 | 291.20 | 271.51 | −5.93% |
| Frozen sea | 707.81 | 686.89 | 696.12 | 698.16 | −1.34% |
| Volcanic sill | 1.90 | 2.20 | 1.48 | 1.76 | +17.24% |
| Volcanic fall | 3.30 | 3.87 | 3.21 | 4.43 | +27.39% |

### Callback alias and size follow-up

Callback selection follows lexical bindings, assignment and branch results
back to parameters. This matters even when a second definition forwards
the callback. List and vector data accessors are identified by their bound
procedures, so shadowing a name cannot classify an unknown call as safe.
Optional entries use zlib level 6. On the same 97 world modules the count
of optional entries fell from 1,767 to 1,569 and generated source fell to
9,681,364 bytes. The browser build covers 98 world modules, 6,956,232 bytes
on main and 9,765,671 here (1.404×). The 1.75× ceiling remains unchanged.

To investigate the two volcanic outliers above, repeat the same two
coordinates in isolation on main and 307037a. Keep the first build separate,
use 101 warm builds per site and report the middle sample after sorting.
In main/PR/PR/main order the sill medians were 1.597, 1.476, 1.532 and
1.481 ms. Fall medians were 3.096, 3.308, 3.134 and 3.815 ms.
Neither earlier slowdown repeated consistently. Profiling just the warm
calls with cProfile showed 202 Zstandard decompressions and 202 pickle
loads on each side, with no calls into python_cps. This measures cached
mesh retrieval. It cannot establish the cost of generating a new mesh.
