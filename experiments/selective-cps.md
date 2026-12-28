# Experiment: cooperative suspension without greenlets

**Draft, not a production proposal.** Baseline: Ocotillo 0.15.8,
`f3885a90cea59b21d2241563d61a6782ba2ad3b7`. No installed compiler,
runtime, SRFI exports, workers, feature identifiers or dependency changes.
The experimental compiler is explicitly selected by an embedding host; it
does not automatically find suspension-capable libraries.

## Compiler and runtime audit

| Source | Finding and constraint |
| --- | --- |
| `lang/expand.py`, `lang/ir.py` | Expansion resolves lexical and global bindings and identifies tail positions. `ir.Call` records arguments, tail status, and optimization hints, but no suspension/effect information. A future analysis belongs after hygienic expansion, before optimized emission; it must track binding identity rather than spellings of `await`. |
| `lang/emit.py` | `_function` emits Python `ast.FunctionDef`; `_call_node` emits direct calls or `TailCall`. Self-tail loops, guarded vector/pair access, callback inlining, and named-let loops are important performance paths. Known direct calls in tail position must also be recognized when introducing a new calling convention. |
| `lang/module.py` | `Compiler` owns two emitters, including a separate immediate evaluator for macro expansion. `compile_selected` temporarily swaps the ordinary emitter for this experiment; macro evaluation and normal library loading are untouched. A production second calling convention needs cache keys, source maps, module/import integration and shared closure cells. |
| `runtime/control_runtime.py` | `TailCall` and trampolines remove tail recursion but do not retain non-tail activations. `call_cc` uses a private exception and invalidates the continuation on exit; it cannot reinstate an activation. `dynamic_wind`, guards, parameters and exception handlers assume ordinary Python stacks. Desktop dynamic state is thread-local rather than task-local. |
| `runtime/base_runtime.py` | Higher-order primitives call their callback directly; a suspension cannot cross ordinary Python frames. Adapters for `map`, `for-each`, `apply` and `call-with-values` demonstrate the necessary dispatch. Other callback-taking primitives and FFI calls need analogous decisions. |
| `srfi/srfi290.sld`, `extensions/ocotillo_future_core.sld` | The current implementation has eager/lazy constructors, `async` expands to the eager constructor, and `await` is a binding alias of `touch`. The internal future record stores a wait procedure and registration procedure. Zero-time touch demands a dormant future; readiness registration does not. This existing abstraction suffices for a cooperative task-backed future without new public bindings. |
| `runtime/srfi18_runtime.py`, `runtime/notifications.py` | Native producers have OS threads, condition-variable waits and one-shot callback registration under the publication lock. Registering after completion delivers inline; withdrawal and publication races must be handled. The experiment never waits on this lock across suspension; notification queues a wakeup on the owner event loop. |
| `runtime/browser_tasks.py` | Browser uses Pyodide JSPI `run_sync` and asyncio; its condition waits already suspend the Wasm stack. Keep this backend rather than imposing native frame overhead on browser code. |
| `runtime/executors.py`, `runtime/workers.py` | Executors and isolated workers handle concurrent/parallel work; keep them separate from cooperative UI tasks. Native Fetch uses blocking urllib3 transport; a scheduler alone does not make it nonblocking. Continue offloading actual blocking I/O, or add an explicit async transport. |

The [published draft of SRFI 290](https://srfi.schemers.org/srfi-290/srfi-290.html)
permits implementation-defined scheduling and requires creation-time parameter
bindings and memoized outcomes. The repository also contains proposed
interfaces not necessarily present in that published revision (notably
readiness callbacks). This experiment targets the repository's API and does
not modify the standard, promise general conformance, or change the existing
desktop worker default.

## Prototype

The selected emitter lowers calls in selected Python functions into explicit
requests and leaves functions without calls as ordinary `def`. This is a
generator-based **one-shot continuation/stack-machine prototype**, a restricted
form of defunctionalized selective CPS, not a full CPS compiler. The explicit
frame stack removes a completed tail activation before dispatching its target.
The generator itself stores the program counter and live locals. A pending
future returns a `Parked` token that can be resumed exactly once; the token is
delimited by the machine entry. No user-visible continuation syntax is added.

A Python function remains a regular callable. At an asynchronous entry a
machine drives its raw generator; at a normal Python entry the wrapper drives
it synchronously. A pending cooperative await through an unadapted
synchronous Python callback is rejected rather than blocked on the GUI thread.
A foreign primitive that itself performs blocking I/O is still blocking.

```scheme
(define (fetch-value task) (+ 1 (await task)))
(define (load-data task update)
  (async (update (fetch-value task))))
(define (start task update)
  (await (load-data task update)))
```

The Python embedding host opts in using `compile_selected` and calls
`await run(Machine(..., adapters=future_adapters(compiler,
cooperative_spawn=True)))`. The eager-constructor adapter creates a real
internal future record wrapping an asyncio task. Existing thread-produced
futures remain consumable, and a lazy native future starts on first demand.
The event-loop thread runs both the selected body and the UI update; a
production task can still offload blocking operations. The experiment
demonstrates creation-time parameter snapshots for task creation and
reinstalls those bindings per scheduler turn. It does not implement general
dynamic scope suspension.

## Qt and JSPI integration

Reactive checkout audited: `vidjuheffex/ocotillo-reactive@dce49a7` (0.6.5).
`qt/src/ocotillo_reactive_qt/handlers.py` currently uses greenlet invocations,
`QTimer.singleShot(0, app, resume)`, pending-subscription withdrawal,
widget-destruction cancellation and per-turn batching. `qt.sld` exports its
own `await` (also supporting callback-style flows) and imports SRFI
`async`; `launch` supports both its own QApplication and embedding in an
existing event loop.

A replacement should not run a nested event loop or require the user to
install one manually. Two reasonable adapters:

- Standalone Reactive can use Qt-integrated asyncio and schedule a machine
  task on the Qt GUI thread. Avoid running `asyncio.run` inside a Qt handler.
- In hosts already owning QApplication, a direct Qt driver can run the
  machine to its next `Parked` state, register a readiness callback, and use
  the existing queued QTimer delivery to resume on the GUI thread. Generalize
  cooperative task creation to use this host scheduler instead of hardcoding
  `asyncio.create_task`. Preserve batching around **each** advance, timeouts,
  cancellation on disposal, and the separate callback-flow API. Replacing
  the greenlet code does not require replacing the Qt application loop.

Browser: keep JSPI stack suspension, with common future and scheduling
semantics. Do not pay generator overhead in the browser unnecessarily.
Neither Qt nor browser execution was exercised by this experiment; the
asyncio owner-thread property was tested on native CPython.

## Why this does not solve full call/cc

A Python generator is a mutable, single execution state. It cannot be cloned
into independent resumable states or replayed without repeating side
effects. A `Parked` token is thus useful for await, not for multi-shot
continuations. Full R7RS call/cc requires persistent explicit continuation
frames (or equivalent CPS closures), with program counters, captured
lexical **locations**, and dynamic-wind transitions between continuation
paths. The continuation's control state must be reusable while mutable
Scheme locations remain shared. Proper tail calls must discard frames.
Capturing through arbitrary Python/C calls remains impossible under this
model; callback bridges need an explicit delimiter or a defined boundary.

A real selective CPS compiler should work at the expanded IR level,
calculate conservative may-capture/may-suspend effects on bindings, propagate
through calls, and treat unproven higher-order calls as effectful or use
guarded dispatch. Keep direct implementations for provably pure procedures,
possibly with lazy companion suspendable variants sharing the same closure
cells. This experiment manually selects compilation units and uses a simple
syntactic lowering rather than performing that effect analysis. It is evidence
about the cost of a calling convention, not a proof of full continuations.

## Measurements

Linux x86-64, CPython 3.12.16, same dependencies, shared runner.
Raw results in [main comparison](results/selective-cps-main.json) and
[selected-path comparison](results/selective-cps-selected.json).
The stock comparison uses three alternating trials of the existing
`benchmarks/compare_compiler.py`; all 17 workloads and the macro benchmark
generated identical Python. Median runtime change +2.89%, median compilation
change -7.23%; individual fluctuations in both directions (including +40%)
are runner noise for unchanged compiler/runtime code, not proof of a zero
regression within a statistical threshold. No production path imports the
experimental module.

Selected-path benchmark (seven rotating samples, median milliseconds):
the debug column isolates some disabled optimizer effects; mixed compiles
the workload normally and calls it from one cooperative wrapper.

| Workload | Normal | Debug | Broadly selected | Mixed |
| --- | ---: | ---: | ---: | ---: |
| fib | 13.30 | 13.08 | 513.49 | 13.34 |
| mutual | 50.05 | 49.57 | 227.99 | 50.19 |
| selftail | 23.24 | 155.83 | 705.37 | 22.61 |
| callbacks | 3.77 | 4.98 | 56.64 | 3.89 |
| mapfold | 45.76 | 90.81 | 619.26 | 37.47 |
| mandelbrot | 5.72 | 5.74 | 9.87 | 5.86 |

Task creation and await (median microseconds per zero-work task, seven
batches of 1,000): raw asyncio 7.43 us, cooperative SRFI task 69.65 us.
The scheduler numbers include task/future setup and dispatch, not network
latency. Shared-runner variation and disabled optimizations limit the
precision and generalization of these numbers; no Python 3.14 measurements.

Conclusion: broad transformation is unacceptable for normal compute-heavy
code. A single cooperative entry around a normal workload shows why selection
matters. These timings do **not** establish that full multi-shot CPS is
cheaper than coroutine compilation. They motivate a subsequent apples-to-apples
native coroutine and explicit persistent-frame benchmark before committing
to either implementation. Keep the current fast path and test realistic
higher-order/UI workloads.

## Reproducibility and remaining gaps

```sh
uv sync --locked
uv run python -m unittest discover -s tests -p test_selective_cps_experiment.py
uv run python -m experiments.benchmark_selective_cps
git worktree add --detach ../ocotillo-main f3885a90
uv run python benchmarks/compare_compiler.py --baseline ../ocotillo-main
make test
```

Focused checks cover same-thread update after a real pending future,
one-shot rejection, nested/map/apply waits, 100,000 mutual tail calls with
bounded continuation depth, synchronous Python callbacks, cancellation and
shared future survival, multiple values, false values, original raised
objects, lazy demand, parameter snapshots, rejection of unsupported foreign
boundaries and unchanged normal compilation. The fixture additionally checks
four synchronous Scheme cases using SRFI 64.

Open gaps: timed touch, `await-all` suspension, fully cooperative lazy jobs,
general `parameterize`/guards/`dynamic-wind` spanning waits, dynamic state
isolation and task lifetime semantics, all higher-order primitives, general
foreign callbacks, cache integration, automatic effect propagation, Qt/JSPI
runtime integration and full call/cc. This is **not merge-ready** and should
not replace the production SRFI or Reactive implementations.
