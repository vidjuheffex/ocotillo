# SRFI 101: segmented measured sequence candidate

The first commit of this draft evaluated strict 2–3 finger trees. Their
unbounded prepend/removal cascades were a counterexample to SRFI 101's
worst-case end bounds. This commit replaces that candidate with a one-sided
regular redundant-digit forest. It is still a sequence kernel, not a
replacement for Scheme pairs. The active runtime is unchanged.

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

## Remaining integration obligations

- Preserve pair-location identity and the suffix identity established in
  #74 even when a fast drop, join or rebalance constructs new sequence
  nodes. This kernel does not model object locations, improper tails or
  cyclic quotations. A simple wrapper cache keyed by whole suffix or a
  linear walk to recover pair identity would invalidate the bounds.
- Validate the full Scheme semantics and thread behavior, not just the
  immutable value sequence. Check hash-table identity consistency if
  a separate logical location token is introduced.
- The literal variadic append bound omits argument count; scanning arbitrary
  empty arguments alone requires linear work in that count. Document and
  seek upstream clarification. Do not mark full compliance on that basis.
- Keep the partial status and leave #73 unchanged until the actual runtime
  integration is complete. This draft is not ready to merge.

References: [SRFI 101](https://srfi.schemers.org/srfi-101/srfi-101.html);
[Hinze and Paterson, Finger trees (2006)](https://www.staff.city.ac.uk/~ross/papers/FingerTree.html);
[Kaplan and Tarjan, Purely Functional Representations of Catenable Sorted Lists (1996)](https://doi.org/10.1145/237814.237865).
The implementation is a one-sided regular-digit design, not a direct port
of either paper.
