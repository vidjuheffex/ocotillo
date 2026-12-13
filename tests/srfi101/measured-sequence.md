# SRFI 101 measured sequence candidate

This draft compares a strict measured 2–3 finger tree against the skew-binary
runtime. It deliberately does not change the Scheme libraries, pair identity,
feature identifiers or documentation status. Do not merge until a replacement
satisfies the entire operation contract.

## Results

A tree contains one to four items at each end, with a middle tree of 2–3
nodes. Cached element counts permit indexed descent and path copying. A
uniform sequence can reuse one node per level. Concatenation recursively
groups only the boundary digits, with bounded work per level; two-argument
concatenation is logarithmic in the total length.

A local test of two compressed sequences with equal lengths counted
allocations through the measured internal-node constructors (not every
Python allocation):

| Elements per input | Internal nodes constructed by concatenation |
| ---: | ---: |
| 1,000 | 19 |
| 1,000,000 | 37 |
| 1,000,000,000,000 | 76 |

The tuple-oracle tests exercise branching histories, persistence, arbitrary
indexed drops and updates, and both ends of very large compressed joins.

## Remaining design obligations

- Strict end insertion/removal is not worst-case constant time: an all-full
  or all-singleton prefix can cascade through every level. The test explicitly
  demonstrates the counterexample; it is not a conformance test passing the
  required bound. Reusing an old full tree can repeat the expensive work.
- The stronger index-sensitive bound on list-tail must be proved separately,
  including all balancing and suffix construction costs.
- Preserve the Scheme-visible pair and suffix identity established in #74;
  a bare sequence tree is not an RPair implementation.
- Preserve improper tails and quotation graph behavior; no Scheme integration
  has been attempted here.
- The literal variadic append bound in SRFI 101 omits the number of arguments.
  Even inspecting arbitrarily many empty inputs takes linear time in that
  number. This is a specification issue, distinct from the realistic
  binary concatenation requirement.

The next candidate should use scheduled or segmented-spine repairs with
worst-case guarantees, rather than simply relabeling an amortized bound.
The existing runtime remains untouched.

References: [SRFI 101](https://srfi.schemers.org/srfi-101/srfi-101.html);
[Hinze and Paterson, Finger trees (2006)](https://www.staff.city.ac.uk/~ross/papers/FingerTree.html);
[Kaplan and Tarjan, Purely Functional Representations of Catenable Sorted Lists (1996)](https://doi.org/10.1145/237814.237865).
