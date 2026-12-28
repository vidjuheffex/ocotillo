# Phase 3: compiled continuation blocks and conservative effect selection

Research only. Builds on [phase 1](selective-cps.md) and
[phase 2](persistent-cps.md). All code remains under `experiments/` and
`tests/`; no installed compiler/runtime, SRFI API, browser backend, dependency,
or package behavior is changed. This is not a proposal to merge or publish.

## Compile the continuation regions instead of interpreting them

The phase-2 persistent machine records a program counter, operand tuple,
lexical locations and parent frame. The frame and wind chain are reusable;
its mutable lexical locations are shared. Phase 3 retains the representation
but compiles expanded IR (via the same verified instruction builder) into
specialized Python basic blocks. Each block uses Python locals for temporary
operands. It performs arithmetic, lexical reads, assignments, branching, and
closure creation without a per-opcode interpreter. At a control boundary it
materializes any outstanding operands and emits a target program counter.
The shared dispatcher handles calls that may capture or suspend, tail
transfers, returns and wind transitions. Synthetic map/wind/values adapters
still use the reference instruction representation where needed.

Ordinary Python calls are recognized by runtime identity/type. A non-tail
call that cannot capture a selected frame runs directly in the generated
block, without allocating a continuation frame. An opaque callback trying to
invoke a control-capable selected closure is still rejected. A generated
call-free leaf can be called directly even from an opaque Python callback;
its frame cannot capture or park. Ordinary map/for-each can use direct
callbacks; control-capable callbacks keep the persistent iterator adapter.
Tail transfers discard the current frame, including indirect `apply` calls.

Rather than require a new AST or write the control machinery twice, this
experiment adds an optional block table to the private phase-2 code record.
The interpreter remains available for comparison. Each generated source unit
uses compiler-owned tokens and a separate constant pool (no interpolation of
Scheme identifiers or data). Neither code objects nor constants integrate
with the production library cache. This is a Python basic-block compiler,
not optimized native machine code nor a complete ahead-of-time CPS compiler.

## Conservative automatic selection

`direct_safe` analyzes expanded IR and resolved lexical binding identities.
It leaves a top-level procedure under the original optimized emitter only if
all of its reachable lexical bodies and calls are proven ordinary by this
restricted analysis. Arithmetic primitive nodes, lexical named-let recursion,
and immutable literal/local lambda calls can qualify. Unknown calls,
including global references in procedure position, stay compiled. An unknown
call can in fact target an ordinary helper: the generated runtime dispatch
then calls that helper directly without saving a frame. No source annotations
or public API changes are necessary for the proof implemented here.

The selector intentionally does **not** assume a currently bound global
procedure stays unchanged. For example, if `target` initially points to an
ordinary function and is later rebound to a capture-capable procedure, a
selected caller must preserve its continuation. A regression test performs
exactly this substitution and reinstates the capture. A separate test verifies
that selected arithmetic/named-let and lexical lambda functions emit the same
Python bytecode as the stock compiler. An assigned lexical procedure is not
inferred direct.

This is a local lexical proof, not a complete interprocedural effect system.
Global self/mutual recursion and unknown higher-order calls are conservatively
selected, including some entirely synchronous workloads. A production global
call graph must account for mutation, aliasing, imports, redefinition, eval,
foreign callbacks, and concurrency. A closed-world immutable-module proof or
guarded safe fallback could improve selection, but assuming immutability or
replaying arbitrary side effects on deoptimization would be unsound. The
stock compiler remains the correct synchronous default in this experiment.
The fast paths assume ordinary Python calls cannot reinstate the selected
Scheme stack; opaque foreign control boundaries remain unsupported.

## Same-thread eager futures using asyncio

An optional private `cooperative_spawn=True` switches the existing SRFI 290
eager-constructor binding (including `async` and `spawn` aliases) by identity
inside the selected dispatcher, not by replacing the public binding. It
constructs the existing internal future record backed by an asyncio task.
The actual Scheme task body and its UI-like callback execute on the owning
event-loop thread; both can await more futures. The existing readiness API
queues resumes on that loop, and no greenlets or extra worker thread is
created by this eager path. An unrelated native threaded producer remains
consumable. Lazy constructors remain the existing native implementation.

`run_task` snapshots active dynamic parameter bindings, installs them per
turn, and restores them while parked. Tests cover a parent changing a bound
parameter after launching a child, a nested eager wait, cancellation of a
wait without cancellation of the shared future, and repeated reinstatement
of a capture after one-shot await. This is not full task-local dynamic state:
parameterize/guard and wind unwinding across exceptional/cancelled exits
remain unsupported. A child task that is cancelled before executing publishes
a cancellation outcome. Owner-loop task lifetime/structured cancellation and
lazy cooperative futures still need production semantics. No Qt or browser
integration is exercised in this phase.

The control engine exposes enter/resume states suitable for direct Qt queued
callback scheduling. A production host adapter should own child creation,
readiness notification, GUI-thread dispatch, per-turn batching, and disposal.
Native asyncio can already drive private `run_task`; existing JSPI remains
unchanged and cannot independently provide reusable multi-shot Scheme frames.
General R7RS call/cc across direct/foreign frames is not implemented.

## Reproduce

```sh
uv run python -m unittest discover -s tests -p 'test_*cps_experiment.py'
uv run python -m experiments.benchmark_compiled_cps
make test
```

The direct path uses unchanged main compiler/runtime code; the phase-1
17-workload main emission comparison is still in
`results/selective-cps-main.json`. The test suite compares compiled frames
against the earlier multi-shot tests, including zero/multiple values, nested
winds, higher-order callbacks, shared cells and 100,000 mutual tail calls.

## Measurements

CPython 3.12.16 on x86_64. Five rotated trials after warmup; medians in milliseconds. All results checked. The original VM is timed with the shared phase-3 dispatcher, so phase-2 numbers are not reused. Normal compiler code is unchanged. No local full test suite ran concurrently with these benchmarks, but the shared host has substantial noise (e.g., mapfold direct ranged 23.8–87.4 ms); raw samples are in `results/compiled-cps-comparison.json`. The mixed case was measured in a separate invocation of the same benchmark helper before starting the full regression suite.

| Workload | Direct | Persistent VM | Native | Compiled | Selective |
|---|---:|---:|---:|---:|---:|
| fib | 11.003 | 1512.934 | 101.864 | 957.977 | 914.109 |
| mutual | 33.524 | 359.414 | 57.642 | 155.145 | 173.182 |
| selftail | 23.890 | 1598.303 | 134.057 | 693.065 | 725.860 |
| callbacks | 2.689 | 112.485 | 23.105 | 24.834 | 26.127 |
| mapfold | 63.733 | 898.310 | 162.600 | 482.221 | 476.388 |
| mandelbrot | 4.482 | 556.435 | 6.282 | 167.249 | 11.499 |

Every workload except Mandelbrot has all top-level procedures selected for compiled blocks because its calls include unknown global or higher-order bindings. Mandelbrot's `escape-time` is proven direct. Callback optimization avoids the synthetic persistent iterator for proven ordinary callbacks; the same multi-shot map test still passes with non-leaf callbacks. Broad compiled CPS remains too slow for global recursion; the lexical proof is not sufficient for universal automatic selection.

### Mixed reactive workload

300,000 arithmetic iterations in a pure named-let helper plus one real SRFI future; same numerical result. The direct reference uses a pre-published future rather than a pending one, because blocking touch would deadlock its owner loop. Other implementations suspend.

| Backend | ms |
|---|---:|
| direct_ready_reference | 12.544 |
| native | 15.289 |
| compiled | 535.896 |
| selective | 14.365 |

The selective path is close to direct and native for this workload; it is not evidence of zero overhead or representative full-app performance. It is evidence that suspension need not impose the CPS representation on a proven pure loop.

### Real pending SRFI future (µs per operation)

Five batches of 1,000: creation, readiness registration, next-turn publication, wakeup and execution. No artificial I/O delay. Uses the same phase-2 future machinery for all compared backends; the compiled paths use the same bare wait driver for this comparison.

| Backend | µs |
|---|---:|
| persistent | 39.77 |
| native | 28.27 |
| compiled | 43.21 |
| selective | 38.24 |

### Cooperative eager task creation + wait (µs per operation)

Five batches of 1,000. Compiled SRFI path uses `run_task`, including parameter binding snapshots, task creation and future outcome publication. Raw asyncio is only a reference (does not allocate a SRFI future or preserve its semantics).

| Backend | µs |
|---|---:|
| compiled_srfi | 85.38 |
| raw_asyncio_reference | 5.67 |

## Decision

Keep production direct compilation and JSPI unchanged. Compiled blocks are a useful foundation for reusable continuations, but cannot replace normal code broadly. The largest next performance lever is interprocedural effect analysis with a sound policy for global mutation/redefinition and higher-order targets. Optimize argument binding/frame layout only after selecting the right call graph, and measure full Reactive workloads before deploying. Native coroutines remain a competitive one-shot-only route. Avoid choosing a public API or scheduler implementation on these microbenchmarks alone.
