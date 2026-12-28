# Phase 2: reusable continuation frames vs native coroutines

This is an isolated experiment on the same draft branch and baseline as
[phase 1](selective-cps.md). No production source, public API, dependency,
compiler defaults or browser backend has changed.

## Three ways to suspend Scheme

- **Generator frames (phase 1):** rewrite selected Python AST calls into
  requests. The generator retains locals and a program counter but cannot
  be cloned or rewound. The explicit trampoline supports one-shot waits.
- **Native coroutines:** lower selected definitions into `async def` with an
  internal await dispatcher and tail requests. The Scheme source does not
  need annotations. Python retains the live frame, but it cannot be copied
  for multi-shot continuations. A normal Python callable façade remains.
- **Persistent frames:** lower expanded Scheme IR into a small instruction
  stream with explicit call/return/tail operations. A non-tail activation
  saves an immutable control snapshot (program counter, pending operands,
  lexical environment and parent frame). Capturing a continuation retains
  the chain rather than copying it. Each invocation creates fresh active
  operands from the snapshot. Lexical locations are shared mutable cells,
  not rolled back, and new lexical bindings create fresh cells. Tail calls
  replace the current activation without growing the chain. This is an
  unoptimized defunctionalized CPS/state-machine backend, not an optimized
  compiler emitting specialized Python continuation functions.

All three can invoke direct Python procedures. Persistent and native
backends also adapt `map`, `for-each`, `apply`, and `call-with-values` so
selected callbacks are not hidden behind the ordinary Python stack. In the
persistent `map`, the intermediate result prefix is itself persistent so
resuming a callback does not accidentally append to its earlier result.
Opaque callbacks attempting to reenter a selected machine are rejected.

## What multi-shot actually does

```scheme
(define saved #f)
(define (capture)
  (let ((x 0))
    (let ((n (call/cc (lambda (k) (set! saved k) 1))))
      (set! x (+ x n))
      x)))
```

With `compile_persistent`, calling `capture` from Python returns 1. Calling
`saved` with 2 then 3 returns 3 then 6: control is reinstated twice, but `x`
is a shared Scheme location. The original invocation has already returned.
Calling a continuation from within a selected procedure abandons that
procedure's current continuation. The prototype also handles zero/multiple
values, binding aliases, callbacks and nested normal/nonlocal wind transitions
(including exiting inner-to-outer and entering outer-to-inner).

This is **multi-shot within a selected entry delimiter**, not unrestricted
R7RS `call/cc`. It does not capture ordinary direct Scheme/Python stack frames
above that delimiter. `dynamic-wind` covers normal returns and continuation
transfers only; exceptions, cancellation, dynamic parameter/handler state,
and reentrant foreign calls are not fully implemented. Unrestricted multi-shot
requires persistent frames for every Scheme activation that a capture may
cross, including higher-order library calls; opaque Python or JS frames
cannot in general be reinstated. A captured continuation may also retain a
large object graph indefinitely. Unwind and lifecycle semantics must be
settled before production use.

## Cooperative scheduling

A pending SRFI 290 `touch` is detected using its existing zero-time poll.
The persistent backend returns a one-shot `Suspended` record; it retains its
frame and dynamic-wind chain. The native backend awaits a signal directly.
Both use `future-on-ready!` with thread-safe owner-loop notification and
withdraw the subscription in a `finally`. A real threaded producer is used
in the regression tests; UI-like callbacks resume on the original event-loop
thread. No greenlets. `await` is recognized by binding identity as `touch`.
The persistent and native comparison backends consume futures but do not yet
adapt the eager/lazy constructors themselves. Phase 1 demonstrates cooperative
eager creation using the same internal future record.

Qt can drive the persistent `enter`/`resume` states from its existing queued
callbacks without owning an asyncio loop. A real adapter must make cancellation
unwind state and preserve Reactive's per-turn batching and widget lifetimes.
For native Python coroutines, use an integrated Qt/asyncio event loop or an
explicit compatible host runner; never nest `asyncio.run` in a GUI handler.
Browser JSPI can remain the efficient one-shot suspension backend. JSPI does
not supply reusable Scheme control snapshots; a separate persistent backend
would be required for full multi-shot continuations in the browser too.
Neither scheduler integration was changed or tested in phase 2.

## Selection and next design

The opt-in selectors here are intentionally broad and not effect inference.
Ordinary production compilation stays unchanged. A production implementation
must propagate effects through resolved direct calls and recursive SCCs, and
conservatively through higher-order calls, unknown imports and dynamic eval.
Pure leaf procedures can remain ordinary direct Python. Unknown callable
boundaries cannot safely be assumed non-suspending or non-capturing. A runtime
calling convention or explicit adapter is required. Native coroutine wrappers
currently use a debug-name emitter, disabling some existing optimizations;
the persistent emitter uses private code constants that cannot be serialized
through the existing module cache. The VM also only supports a subset of IR,
with unsupported forms rejected; it is not a general replacement for `Emitter`.

Possible production direction: share one effect/calling-convention analysis,
keep direct compilation for proven ordinary code, and specialize control
frames or generate continuation functions only for paths that may capture.
Use native asyncio or Qt as schedulers, not as representations of multi-shot
Scheme control. Avoid switching all code into this VM. Before choosing a
single backend, optimize a representative compiled persistent backend and
measure real Reactive callbacks, closure allocation, `call/cc` retention,
Python interop and cancellation. Do not change SRFI 290's public API.

## Reproduce

```sh
uv run python -m unittest discover -s tests -p 'test_*cps_experiment.py'
uv run python -m experiments.benchmark_persistent_cps
make test
```

The phase 1 main-vs-branch check remains in `results/selective-cps-main.json`.
Phase 2 only adds private experiment modules and tests, so regular compiler
code remains byte-for-byte unchanged from that baseline.

Native coroutines still consume Python coroutine/recursion depth for non-tail
calls; the native tail trampoline only addresses tail calls. The native
callable façade rejects reentry while an event loop is running, even when
that particular invocation would finish synchronously. This is another
reason not to treat the comparison backend as transparent Python interop.

## Measured comparison

CPython 3.12.16, x86_64, five rotated trials per workload after a warmup, in a single asyncio loop. All return values checked against the existing benchmark expectations. Timings are medians in milliseconds. `mixed` selects only a wrapper around the stock workload. A regular regression suite was also running on this shared machine; these are exploratory timings, not low-noise production claims. Raw samples are in `results/persistent-cps-comparison.json`.

| Workload | Direct | Generator | Persistent | Native | Mixed generator | Mixed persistent | Mixed native |
|---|---:|---:|---:|---:|---:|---:|---:|
| fib | 12.581 | 433.831 | 1495.834 | 103.608 | 12.968 | 12.698 | 12.878 |
| mutual | 48.319 | 229.477 | 479.307 | 81.837 | 49.832 | 49.625 | 48.786 |
| selftail | 22.741 | 720.322 | 1836.064 | 177.303 | 23.251 | 21.745 | 22.529 |
| callbacks | 4.143 | 49.304 | 178.851 | 29.335 | 2.617 | 2.648 | 3.572 |
| mapfold | 31.116 | 582.214 | 1119.182 | 246.505 | 30.686 | 73.645 | 30.667 |
| mandelbrot | 5.925 | 10.174 | 772.383 | 7.392 | 6.315 | 6.010 | 6.164 |

Pending future: same real SRFI internal future record, readiness delivered on the next loop turn. Five batches of 1,000 operations; medians in microseconds. Raw asyncio is a reference only, not the same future abstraction. This includes future allocation, registration, notification, wakeup and execution; it is not a pure frame-switch benchmark.

| Backend | µs per pending future |
|---|---:|
| generator | 51.73 |
| persistent | 53.15 |
| native | 39.24 |
| raw_asyncio_reference | 6.17 |

The broad transformation penalizes computation; the direct fast path is essential. These are rough implementations rather than the inherent lower bound of CPS. Native is the cheaper one-shot route in this experiment, while only persistent supports multi-shot. For UI waits, the differences are small relative to actual I/O, but event-loop turn overhead matters for high-frequency reactive updates.
