# Lazy continuation materialization across Scheme calls

**Keep the current compiler in production.** Saving fewer persistent
frames helps, but the remaining synchronous regressions rule out a default
switch. This work adds no configuration setting, greenlet dependency or
change to SRFI 290. It builds on [native loop regions](loop-regions.md).

## Two separate costs

The [new probe](lazy-calls.scm) adds 20,000 integers through two non-tail
Scheme calls per iteration. The innermost procedure can await a future
on a negative input. Every timed input is nonnegative. This tests the
cost of a possible wait on the synchronous path. Separate tests actually
suspend at the same kind of call site.

1. The iterative dispatcher now borrows the caller's operand list and
   keeps a temporary return record with the code, return location and
   lexical environment. A normal return pops this record. Tail transfers
   reuse the existing caller. Only a pending wait, a capture or installation
   of a guard converts live records to immutable frames with tuple operands.
   Ready waits need no conversion. Guard installation still saves its
   target eagerly because the exception handler can outlive this driver.
   A second capture shares the immutable prefix. Invoking a continuation
   discards the abandoned return stack. Lexical cells remain shared.
2. A generated loop can also call an eligible fixed-arity Scheme helper
   directly. The helper keeps arguments in Python locals and returns a
   value or an exit carrying the instruction and live data. An exit
   rebuilds each caller at the instruction following the child call.
   The original callee and arguments have already been evaluated.
   No source prefix runs again. Generated non-tail calls are bounded to
   16 levels per loop entry. Deeper calls transfer to the iterative
   dispatcher. Tail calls still use its existing tail-transfer convention.

The helper path checks the actual callee, runtime and arity. It is limited
to selected procedures linked in the same compilation with supported
instructions and immutable promoted bindings. Loop bodies still check
target identity on every call. Procedures containing named loops, rest
arguments or unsupported instructions keep the previous block path.
Ordinary invocations outside generated regions benefit from the return
stack change alone. No foreign Python frame is copied or made resumable.

The distinction matters. In a preliminary run the transient stack alone
reduced the probe's persistent frame count from 40,000 to zero, yet
still took 194.72 ms against 213.16 ms previously. A separate cProfile
run showed 60,002 calls to Closure.bind. The generated helper path
reduced that count to two. This preliminary run was unpinned and is
separate from the comparison below.

## Benchmark

Linux x86-64, CPython 3.12.16. Main is
`f3885a90cea59b21d2241563d61a6782ba2ad3b7`. Previous is the tree of
PR 177 at `942ea896a89d66a472f619c0cb52dd7647c04925`. All three builds
used the same interpreter, CPU affinity, 17 original workloads and one
new probe. Each imports SRFI 290. Three fresh processes per build ran
in rotating order with separate caches. Each process checked one warmup
and three timed executions per workload. Times are medians of nine calls
in milliseconds, excluding compilation. Every result matched.

Frame counts measure calls to the persistent Frame constructor in one
untimed invocation. All three warmups had to agree. The original constructor
was restored before timing. These are not total allocation counts. They
exclude temporary tuples, lists, Python frames, closures and cells. The
change column is elapsed time relative to the preceding revision. Negative
means faster. The host is shared, so small differences are uncertain.

| Workload | Main | Previous | Current | Current / main | Change | Previous frames | Current frames |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| buildlist | 4.34 | 4.11 | 4.15 | 0.96× | +1.0% | 0 | 0 |
| callbacks | 3.15 | 4.83 | 4.73 | 1.50× | -2.1% | 0 | 0 |
| callcc | 16.09 | 516.83 | 436.97 | 27.16× | -15.5% | 55,000 | 2,000 |
| closures | 6.38 | 9.39 | 7.89 | 1.24× | -16.0% | 0 | 0 |
| deriv | 32.10 | 1256.66 | 1027.19 | 32.00× | -18.3% | 131,000 | 0 |
| fib | 10.70 | 13.59 | 12.69 | 1.19× | -6.6% | 0 | 0 |
| interop | 13.93 | 28.44 | 25.99 | 1.87× | -8.6% | 0 | 0 |
| lists | 29.80 | 43.76 | 43.43 | 1.46× | -0.8% | 0 | 0 |
| mandelbrot | 5.77 | 7.45 | 5.69 | 0.98× | -23.6% | 0 | 0 |
| mapfold | 34.25 | 38.88 | 41.51 | 1.21× | +6.8% | 0 | 0 |
| mutual | 36.44 | 37.37 | 38.31 | 1.05× | +2.5% | 0 | 0 |
| nqueens | 9.15 | 10.12 | 12.24 | 1.34× | +21.0% | 0 | 0 |
| selftail | 21.26 | 19.25 | 21.62 | 1.02× | +12.3% | 0 | 0 |
| sieve | 14.39 | 70.84 | 68.40 | 4.75× | -3.4% | 1 | 0 |
| strings | 42.68 | 69.45 | 66.19 | 1.55× | -4.7% | 0 | 0 |
| tailcall | 18.67 | 17.62 | 18.16 | 0.97× | +3.1% | 0 | 0 |
| tak | 8.80 | 12.83 | 9.75 | 1.11× | -24.0% | 0 | 0 |
| lazy-calls | 3.99 | 262.59 | 16.83 | 4.21× | -93.6% | 40,000 | 0 |

The probe ran 15.6× faster than the preceding revision, with one loop
entry and zero exits instead of 20,001 entries and 20,000 exits. It
still took 4.21× main. The sieve took 4.75× main. N-queens was 21%
slower than the prior revision despite using neither persistent frames
nor loop regions in either revision. The difference is worth tracking,
but these samples alone cannot establish a cause. Total load time across
18 files (median of three process totals) was 73.55 ms on main, 106.77 ms
previously and 118.79 ms now.

The call/cc benchmark retains one persistent frame per actual capture,
with 2,000 exits. Symbolic differentiation still exits its outer loop
1,000 times even though it creates zero persistent frames. A separate
cProfile invocation of the latter showed 131,002 specialization checks,
382,000 direct-call checks and 107,002 argument bindings. The dispatch
loop had the largest self time. The next place to look is repeated
classification and binding across recursive Scheme calls and callbacks
that cannot use the current helper path. Further reducing persistent
frame creation cannot directly speed up a run that constructs none.

[Raw timings, frame counts and entry counts](results/lazy-calls.json)
include per-file load time, separate from the timed calls above.

## Checks and reproduction

83 focused tests passed on the same CPython version, including the SRFI 64
multi-shot checks. Tests cover a ready wait, a pending wait inside a helper,
one-shot resume, two parked invocations completing in reverse order, a
jump abandoning live callers, shared captured prefixes and deep non-tail
recursion. Eight offscreen PySide6 tests passed with the companion Qt driver.
Browser JSPI and full continuations across arbitrary host frames remain
outside this comparison. There is no change to the installed runtime.

From the candidate checkout, with the two sibling worktrees at the
revisions above, use a CPU available to the current process.

```sh
python -m unittest discover -s tests -p 'test_*cps_experiment.py'
taskset -c 3 python experiments/benchmark_higher_order.py ../ocotillo-main ../ocotillo-before-lazy
```
