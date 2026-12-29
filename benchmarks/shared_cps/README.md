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
joins become assignments. Real return points become closures that share the
original mutable cells. Calling from Python starts a fresh trampoline.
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
| Fibonacci | 1.004 | 0.986 |
| Self tail calls | 0.992 | 1.002 |
| Sieve | 1.014 | 0.997 |
| Closures | 0.991 | 1.001 |
| Callbacks | 1.005 | 0.986 |
| Map and fold | 0.990 | 1.015 |
| Escape-only search | 0.998 | 1.005 |

The three-process medians meet the experimental 2% standalone, 5% mixed
and 10% escape-only budgets. Some individual runs exceed 2%. These are
warmed execution measurements. Loading a mixed module incurs extra work
to build the persistent blocks. Scheduling needs separate measurement.

The cold probe places a capture behind an untaken branch in mutual recursion.
The prior revision measured 15.23 times stock time. The guarded entry now
measures 0.998 times stock (0.995 to 1.037 across processes). Forcing the
same recursion through CPS still costs 9.71 times stock. The guard removes
this cost only for proven inputs. Each process also resumed the same
continuation 45,000 times across nine batches. The median of process medians
was 0.98 microseconds per resume.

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
