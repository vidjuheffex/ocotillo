# Selective CPS inside named loops

**Do not ship this revision.** Calls into Python, string processing and
the sieve improved substantially. The remaining cost of control transfers
and synchronous regressions rules out making this the default. There is
no user-facing switch or change to installed SRFI 290 bindings.

## What the compiler emits

The [previous selector](higher-order.md) still handles whole procedures
that can run directly. For a procedure that needs resumable blocks,
`LoopBuilder` looks at each named let independently. Inside a supported
loop, the new entry block runs a Python `while` loop. It holds parameters,
immutable local bindings and intermediate operands in Python locals.
Conditions use Scheme truth semantics. A self tail call reassigns the
parameters in parallel from already evaluated operands and continues.

A normal Python call stays in the loop. Each call site remembers the
identity of its last direct target during the activation. The operator
is still read on each iteration before evaluating the arguments. A changed
identity is reclassified using the runtime's own dispatch rules, including
the Qt adapter. Classification is assumed stable for a given identity
during the activation. An arbitrary Python frame still cannot suspend
and reenter selected Scheme code.

When a call needs the control dispatcher, the exit saves the live
operands, including the operator and already evaluated arguments, and
reconstructs the current lexical environment. The dispatcher consumes
the **original call instruction**. Resumption uses the existing block
after that call, then the next self tail call can reenter the native loop.
Neither the loop prefix nor the call arguments run twice. Generating that
exit requires the compiler's operand layout and control locations.

A non-tail nested loop can return directly. On an inner exit, the runtime
materializes the pending outer continuation frames in lexical order.
Tail-position nested loops transfer through the existing dispatcher.
Nested loops still allocate environments and closures on entry, even
when they never exit early. Writes to promoted variables, unsupported
instructions and non-loop named lets retain ordinary block lowering.
Closures preserve distinct immutable iteration values and share existing
outer cells. Captures remain delimited to selected Scheme execution.

## Results

CPython 3.12.16 on Linux x86-64, with all three variants rerun together.
Main is `f3885a90cea59b21d2241563d61a6782ba2ad3b7`. Previous is the
tree of PR 177 at `195c6f4138c00f51e3f7d2c70ea5f9edb2240de0`.
The Scheme benchmark sources are identical. Each worker bootstraps
Ocotillo and imports SRFI 290. Times measure synchronous workload
execution. These workloads do not measure pending future latency.

Median milliseconds from nine successful timed invocations per variant
and workload. Each of three rotated rounds starts a fresh process per
variant, with separate build directories, one checked warmup and three
checked calls. All results matched the fixtures. Small differences on
this shared host are noisy. The last two columns count native loop entries
and exits to the dispatcher through the first warmup. Zero entries here
indicate that the previous whole-procedure guard handled the workload.
Exits count control transfers, including calls that complete synchronously.

| Workload | Main | Previous | Current | Current / main | Previous / current | Entries | Exits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| buildlist | 3.94 | 4.81 | 3.82 | 0.97× | 1.26× | 0 | 0 |
| callbacks | 3.16 | 4.27 | 3.99 | 1.26× | 1.07× | 0 | 0 |
| callcc | 15.19 | 460.24 | 449.97 | 29.61× | 1.02× | 2002 | 2000 |
| closures | 7.28 | 7.59 | 6.81 | 0.94× | 1.11× | 0 | 0 |
| deriv | 30.48 | 926.85 | 1096.56 | 35.98× | 0.85× | 1001 | 1000 |
| fib | 10.42 | 8.66 | 9.82 | 0.94× | 0.88× | 0 | 0 |
| interop | 13.84 | 274.53 | 25.60 | 1.85× | 10.72× | 1 | 0 |
| lists | 28.00 | 26.58 | 28.37 | 1.01× | 0.94× | 0 | 0 |
| mandelbrot | 5.36 | 5.56 | 5.19 | 0.97× | 1.07× | 0 | 0 |
| mapfold | 33.31 | 31.23 | 36.30 | 1.09× | 0.86× | 0 | 0 |
| mutual | 35.66 | 39.17 | 39.02 | 1.09× | 1.00× | 0 | 0 |
| nqueens | 9.72 | 9.49 | 10.26 | 1.06× | 0.92× | 0 | 0 |
| selftail | 20.09 | 21.61 | 18.64 | 0.93× | 1.16× | 0 | 0 |
| sieve | 13.16 | 379.45 | 61.77 | 4.69× | 6.14× | 3247 | 0 |
| strings | 40.99 | 167.66 | 48.55 | 1.18× | 3.45× | 1 | 0 |
| tailcall | 15.36 | 15.93 | 13.43 | 0.87× | 1.19× | 0 | 0 |
| tak | 8.94 | 10.53 | 8.96 | 1.00× | 1.17× | 0 | 0 |

[Raw samples](results/loop-regions.json) include per-file load times.
Median total load time for all 17 sources was 69.20 ms on main,
75.09 ms previously and 76.87 ms now. Load includes compilation, linking
and top-level execution after setup.

- The interop loop completed 100,000 calls to Python's `math.isqrt`
  with one native entry and zero exits. It still took 1.85× main.
- The sieve took 4.69× main despite zero exits. Its 3,247 entries still
  set up nested loop environments. The generated calls also lack the
  stock emitter's specialized vector access.
- The symbolic derivative took 18% longer than the preceding revision.
  It exits once per outer iteration. The call/cc workload also exits
  each iteration. These timings cannot isolate how much comes from
  rebuilding state versus the downstream recursive and callback work.
  A useful next measurement is the cost of a selected Scheme call that
  returns normally compared with one that actually captures or suspends.
- Full multi-shot call/cc across untransformed frames, automatic host
  selection and production cache integration remain unresolved. This
  revision makes no change to the JSPI backend or installed Qt handlers.

## Verification

The 74 focused tests include mid-iteration rebinding to a pending wait,
one-shot resume, repeated nested continuation invocations through SRFI 64,
three nested partial sums, exception cleanup, iteration captures and a
100,000-step bounded-stack loop. Eight companion offscreen PySide6 tests
passed on the same interpreter. Browser execution was not measured.

Run from this checkout with the other two revisions in sibling directories.

```sh
python -m unittest discover -s tests -p 'test_*cps_experiment.py'
python experiments/benchmark_higher_order.py ../ocotillo-main ../ocotillo-before-loops
```
