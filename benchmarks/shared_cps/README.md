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
use generated closures. Saved continuations accept one value and transfer
directly to the captured return point.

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
| Fibonacci | 0.993 | 1.003 |
| Self tail calls | 1.005 | 1.008 |
| Sieve | 0.997 | 0.990 |
| Closures | 0.982 | 1.010 |
| Callbacks | 0.995 | 0.985 |
| Map and fold | 0.990 | 1.010 |
| Escape-only search | 1.003 | 1.002 |

The standalone budget is 2%, mixed is 5%, and escape-only is 10%.
Individual timings vary. These are warmed execution measurements and exclude
the cost of building persistent blocks. Scheduling needs separate measurement.

The cold probe never takes the capture branch. With guards it measures
0.983 times stock. Forcing CPS costs 5.84 times stock, compared
with 9.71 times stock in the previous revision. The shallow saved-location
probe took 0.89 microseconds per resume.

### Actual recursive capture

The walk increments a counter on every visit, saves a continuation at zero,
then completes all pending additions. The resume probe invokes that saved
continuation repeatedly. It checks that the counter does not advance.
Stock Python cannot perform this re-entry. Both columns use persistent CPS.
Each process alternates 24 timed pairs of 200 calls after two warmup pairs.
Times are microseconds per operation, with ratios from paired samples.

| Operation | Depth | Closure CPS | Compact CPS | Ratio |
| --- | ---: | ---: | ---: | ---: |
| Walk and capture | 12 | 9.57 | 6.03 | 0.633 |
| Resume | 12 | 1.76 | 0.97 | 0.552 |
| Walk and capture | 100 | 66.57 | 36.75 | 0.552 |
| Resume | 100 | 14.60 | 7.34 | 0.507 |

## Boundaries

Only fixed-arity definitions in an implicit (scheme base) environment are
supported. Initializers must be direct and cannot capture or cache a selected
procedure. No external rebinding, mutable data that hides callable references,
dynamic loading or arbitrary higher-order host calls. The selected subset
supports local mutation, global stores, simple binary primitives, conditionals,
sequencing, ordinary and named let, lexical closures and single-value call/cc.
There is no protection against using this prototype outside its assumptions.

A Python entry delimits the continuation. No capture of host frames,
dynamic-wind, parameter or handler restoration, multiple values or scheduling
integration. The other backend has not been ported to this graph. Keep both
public targets escape-only until common semantics and costs are validated.
Future benchmarks should include unknown callback targets and effectful
branches that must stay on the persistent path.
