# SRFI 101: segmented measured sequence candidate

The first commit of this draft evaluated strict 2–3 finger trees. Their
unbounded prepend/removal cascades were a counterexample to SRFI 101's
worst-case end bounds. This commit replaces that candidate with a one-sided
regular redundant-digit forest. The final integration uses the kernel as the active Scheme pair representation.

## Representation and complexity argument

At each rank there are one to four ordered trees with equal-height children
of arity two or three. Every rank below the final rank is present. A tree
at rank r has at least 2^r leaves. Digits of width one are low, two neutral,
and three or four high. Ignoring neutral digits, nonterminal extremes
alternate between low and high. The final digit is exempt.

A segment consists of a linked run of neutral digits, a terminating extreme
(or final digit), and the higher segment. A segment retains a direct
reference to the terminating digit; changing it does not rebuild the run.
All nodes and segments are immutable and carry element counts.

- Prepend/removal can create a conflicting extreme. Repair the next matching
  nonterminal extreme directly. A high repair links two or three children
  and leaves a low digit; a low repair borrows one higher tree and leaves
  a high digit. The latter can require one additional high repair. Alternation
  ensures adjacent digits have room for the carry or borrow. The terminal
  exception takes at most one extra link. No loop proportional to rank occurs.
- The rank containing position k is O(log(k+1)), since every preceding rank
  has a tree containing at least 2^r elements. Indexed descent and path
  replacement take O(log(k+1)), hence O(min(k+1, log(n+1))).
- To concatenate, fold each forest into one balanced tree, carrying at
  most three trees per rank. A lone shorter carry is only one rank shorter.
  Thus the fold takes linear work in the number of ranks. Joining two
  balanced trees descends the height difference, splitting overflow nodes.
  Unzip the joined left spine, then normalize the digits from high to low.
  Total binary join work is O(log(n+1)).
- To drop k elements, locate the retained leaf by rank. Split its tree
  along the search path, joining right siblings. Rank differences telescope
  along the path: a join raises the partial suffix to at least the rank of
  the sibling, so total split work is linear in the selected rank.
  Join with at most one neighboring tree if the prefix has shrunk in rank;
  fill one missing rank with a bounded borrow if necessary. Normalize the
  reconstructed lower digits and reuse the higher segments. This gives
  O(log(k+1)) candidate work, not a walk across k logical pairs.
- Repeat constructs one shared tree per binary rank, then a bounded digit
  per rank. Allocation and work are logarithmic. Count is cached, and
  ordinary construction by prepending is linear.

These are algorithmic bounds in the usual unit-cost model; Python allocation,
arbitrary-size integer arithmetic, garbage collection and synchronization
are not measured as constant wall-clock latency. The invariant argument and
the operation-count tests are complementary, not a proof of the complete
Scheme interface.

## Local validation (CPython 3.13.5)

Seven standalone test methods passed, covering 16,384 pairs of small
concatenations, all small indexed changes and suffixes, compressed counts
1–9,999, valid digit patterns through six ranks, and 20,000 branched
persistent-history iterations. The adversarial cases construct long neutral
runs with conflicting extremes and test both operations on the same
unchanged input.

Measured kernel function entries (including generator resumes):

| Neutral ranks | Prepend (remote high repair) | Removal (remote low/high repair) |
| ---: | ---: | ---: |
| 2 | 41 | 61 |
| 8 | 41 | 61 |
| 20 | 41 | 61 |
| 64 | 41 | 61 |
| 128 | 41 | 61 |

| Elements per joined input | Binary join | Drop 100 from result |
| ---: | ---: | ---: |
| 1,000 | 402 | 228 |
| 1,000,000 | 1,017 | 228 |
| 1,000,000,000,000 | 2,135 | 238 |
| 2^128 | 8,126 | 218 |

These counts are not allocations or timings. The tests use generous fixed
bounds rather than pinning interpreter-dependent counts. They also check
contents against independent tuples and verify rank, regularity and cached
measure invariants after transformations.

## Original integration obligations

- Preserve pair-location identity and the suffix identity established in
  #74 even when a fast drop, join or rebalance constructs new sequence
  nodes. The original kernel did not model object locations, improper tails or
  cyclic quotations. A simple wrapper cache keyed by whole suffix or a
  linear walk to recover pair identity would invalidate the bounds.
- Validate the full Scheme semantics and thread behavior, not just the
  immutable value sequence. Check hash-table identity consistency if
  a separate logical location token is introduced.
- The literal variadic append bound omits argument count; scanning arbitrary
  empty arguments alone requires linear work in that count. Document and
  seek upstream clarification. Do not mark full compliance on that basis.
- Keep the partial status and leave #73 unchanged until final validation.

References: [SRFI 101](https://srfi.schemers.org/srfi-101/srfi-101.html);
[Hinze and Paterson, Finger trees (2006)](https://www.staff.city.ac.uk/~ross/papers/FingerTree.html);
[Kaplan and Tarjan, Purely Functional Representations of Catenable Sorted Lists (1996)](https://doi.org/10.1145/237814.237865).
The implementation is a one-sided regular-digit design, not a direct port
of either paper.

## Runtime integration

Each leaf has a namespace. A pair location is the namespace and the
number of pairs remaining in its finite segment. Prepend gives a new leaf
a new namespace. Append retags copied input forests by rank, and shares
the final argument's namespace/offsets. Indexed replacement retags only
the copied prefix through the changed index. Lazy tags are pushed down only
when a bounded-arity node is split, joined or traversed. This adds constant
work per visited node and does not materialize a repeated list.

The terminal and total finite length are stored separately from the
sequence; improper tails and proper-list tests take constant work.
Quotation builds finite cycle descriptors for cyclic cdr graphs. A finite
prefix may end at a cyclic pair, and a cycle position is addressed by
modulo indexing. Updates beyond the finite prefix copy through the given
index; the finite-chain complexity analysis does not assume a finite length
for a cycle.

Logical locations determine Scheme eq? and eqv? and both identity hash
policies. Different wrappers may denote the same location; no dictionary
lookup, resize, or whole-list traversal is required for pair identity.
Ordinary mutable and immutable linear pairs retain their existing semantics.
Repeated cdr on one wrapper may cache the immediate suffix; concurrent
publication is synchronized without executing Scheme callbacks under a lock.

Local CPython 3.13.5 validation ran the seven existing sequence tests and
seven integrated runtime tests with minimal stubs for the unrelated compiler
and control modules. Full Scheme, wheel and browser integration is covered
by the existing CI workflow and the additional Scheme and identity-hash
contracts. Operation counts include rank scans and tagging. The new tests
exercise 10,000 additional branched histories, copied prefix and shared
suffix locations, large joins up to 2^128 elements, cyclic quotation, and
concurrent views. This does not yet establish every published SRFI claim;
the arbitrary-arity append wording remains an upstream question.
