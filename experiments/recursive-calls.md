# Direct calls through recursive Scheme procedures

**Do not ship this revision.** Symbolic differentiation reached roughly
the speed of main. Mutual non-tail calls with a possible wait still cost
2.74× main. The sieve and call/cc remain large regressions. There are
no changes to the installed compiler, host drivers or public interfaces.

## Two separate changes

The compiler can now link non-tail global call sites after generating all
the local helpers, including both sides of a recursive cycle. Each site
keeps its expected operator and generated target. The identity test uses
the operator loaded before argument evaluation. Rebinding takes the general
path without replaying arguments. The iterative dispatcher can enter an
eligible helper with positional values, avoiding a dictionary of cells on
ordinary entry. The [previous bounded helper path](lazy-calls.md) still
transfers to the dispatcher after 16 nested calls. Tail calls transfer
without growing the return stack. Suspension recovers the already evaluated
operands at each level. The depth counter now includes live helper calls.

Separately, the guarded graph compiler accepts quoted symbol trees and
recognizes the runtime identities for eq? and cddr. The stock emitter
rebuilds compound Scheme literals per evaluation. An incoming mutable tree
is validated at each guarded entry. Cyclic or shared pair structures,
improper tails, foreign values and Python subclasses fall back. The check
can take linear time and space. As before, this assumes a single owner
with stable bindings during a verified synchronous region. Guarded code
retains the stock compiler's Python stack limits for non-tail recursion.

The distinction matters for interpreting the results. The derivative
benchmark now qualifies for a whole guarded graph. The new
[recursive probe](recursive-calls.scm) cannot use that optimization.
It makes 5,000 calls to a pair of mutually recursive procedures, each
descending 12 non-tail edges. A negative input awaits an SRFI 290 future.
The timed inputs return synchronously. Separate tests suspend in recursion.

## Measurements

CPython 3.12.16 on Linux x86-64 with affinity to CPU 3. Main was
`f3885a90cea59b21d2241563d61a6782ba2ad3b7`. Previous was the tree of
PR 177 at `0867c04aa327eea20c90c61abc3b36751ae9fc79`. All variants used
the same 17 original Scheme workloads and two additional probes with SRFI
290 imported. Each build ran in three fresh processes with rotated order
and separate build directories. Each process checked one warmup and three
timed calls per workload. All results matched.

Median ms of nine warmed calls, excluding load time. Negative change means
less elapsed time than the previous revision. Frame counts are persistent
Frame constructions during one untimed warmup, checked across all three
rounds. Small differences can reflect shared host noise.

| Workload | Main | Previous | Current | Current / main | Change | Previous frames | Current frames |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| buildlist | 3.90 | 3.80 | 3.66 | 0.94× | -3.8% | 0 | 0 |
| callbacks | 3.03 | 3.76 | 3.47 | 1.14× | -7.7% | 0 | 0 |
| callcc | 15.35 | 377.11 | 400.49 | 26.10× | +6.2% | 2,000 | 2,000 |
| closures | 6.79 | 6.36 | 6.36 | 0.94× | +0.0% | 0 | 0 |
| deriv | 31.45 | 843.33 | 29.06 | 0.92× | -96.6% | 0 | 0 |
| fib | 10.54 | 9.42 | 9.53 | 0.90× | +1.2% | 0 | 0 |
| interop | 13.47 | 23.12 | 23.54 | 1.75× | +1.8% | 0 | 0 |
| lists | 29.49 | 29.60 | 24.64 | 0.84× | -16.8% | 0 | 0 |
| mandelbrot | 5.27 | 4.90 | 5.22 | 0.99× | +6.6% | 0 | 0 |
| mapfold | 30.03 | 31.78 | 32.13 | 1.07× | +1.1% | 0 | 0 |
| mutual | 32.23 | 31.48 | 33.27 | 1.03× | +5.7% | 0 | 0 |
| nqueens | 10.07 | 8.74 | 8.42 | 0.84× | -3.7% | 0 | 0 |
| selftail | 17.12 | 19.94 | 17.99 | 1.05× | -9.8% | 0 | 0 |
| sieve | 11.88 | 53.43 | 62.88 | 5.29× | +17.7% | 0 | 0 |
| strings | 38.16 | 47.04 | 50.81 | 1.33× | +8.0% | 0 | 0 |
| tailcall | 12.76 | 14.81 | 14.31 | 1.12× | -3.4% | 0 | 0 |
| tak | 8.16 | 8.64 | 8.62 | 1.06× | -0.2% | 0 | 0 |
| lazy-calls | 3.35 | 13.12 | 9.62 | 2.87× | -26.7% | 0 | 0 |
| recursive-calls | 6.92 | 25.34 | 18.96 | 2.74× | -25.2% | 0 | 0 |

[Raw samples and input trees](results/recursive-calls.json) include
top-level loading and compilation separately. Median total load across
19 files was 61.30 ms for main, 93.29 ms previously and 90.13 ms now.
The sieve took 17.7% longer than previously. Call/cc took 6.2% longer.
The timings alone cannot establish why those differences occurred.

Separate cProfile runs of one compiled run procedure per build gave the
following counts. They are excluded from the timings.

| Procedure and counter | Previous | Current |
| --- | ---: | ---: |
| Symbolic derivative, specialize | 131,002 | 1 |
| Symbolic derivative, direct_callable | 382,000 | 0 |
| Symbolic derivative, Closure.bind | 107,002 | 0 |
| Recursive probe, helper_target | 60,001 | 1 |
| Conditional wait probe, helper_target | 20,001 | 1 |
| Call/cc, Closure.bind | 108,002 | 108,002 |
| Call/cc, map_code | 51,000 | 51,000 |

The main uncovered case is a selected callback inside a list iterator.
The call/cc workload uses for-each to escape on the first match. The
dispatcher still builds per-element instructions and binds callbacks.
An iterator that can preserve its current list position and pending
callback on transfer is worth measuring next. Repeated invocation of
saved continuations must still see the correct prefix and remaining tail.

## Verification

90 focused tests and eight offscreen Qt integration tests passed on the
same Python. New coverage includes a 2,000-level parked mutual recursion,
operator rebinding during argument evaluation, reusable captures checked
with SRFI 64, foreign data guards and a named let with no recursive calls.
The last case uncovered a mismatch with the leaf block calling convention.
After fixing it, an additional checked run confirmed all 19 results and
verified that none of the benchmark inputs compile such a leaf loop.
No browser or CI result is claimed.

Run from the candidate checkout with sibling worktrees at the revisions
above, choosing an available CPU on the host.

```sh
python -m unittest discover -s tests -p 'test_*cps_experiment.py'
taskset -c 3 python experiments/benchmark_higher_order.py ../ocotillo-main ../ocotillo-before-direct
```
