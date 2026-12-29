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
| Fibonacci | 0.987 | 0.989 |
| Self tail calls | 0.997 | 1.004 |
| Sieve | 1.024 | 0.987 |
| Closures | 0.997 | 1.010 |
| Callbacks | 0.994 | 1.002 |
| Map and fold | 1.004 | 0.993 |
| Escape-only search | 1.004 | 0.992 |

The standalone sieve exceeds the proposed 2% budget by 0.4 percentage points.
Mixed results meet 5% and escape-only meets 10% in this sample. The tests
check routing, and selected examples compare direct bytecode. More runs on
a quiet machine are needed to establish a 2% bound. Load costs and cooperative
scheduling need independent budgets.

The negative control puts a real capture behind an untaken branch inside
mutual recursion. Its connected group runs 15.23 times as slowly even though
no continuation is captured. Each process also resumed the same continuation
45,000 times across nine batches. Median time per resume was 1.28 microseconds.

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
The next optimization to measure is splitting cold capture branches without
replaying operands or effects already executed on the direct path.
