# SRFI 101 complexity caveats

Random-access pairs use a persistent regular-digit forest of measured 2–3
trees. A bounded number of carry/borrow repairs maintains constant-time
pair operations. Binary concatenation takes logarithmic work, and dropping
or replacing an indexed prefix takes logarithmic work in the index, for
finite chains. Repeated lists share trees and require logarithmic allocation.
Scheme pair identity is a logical location: independently produced views of
the same suffix compare equal under eq? and eqv?, and have consistent identity
hashes. Python wrapper identity need not be the same. Copied prefixes acquire
new locations, and the final suffix retains its locations. Quotation preserves
shared datum labels and cycles, including cyclic cdr chains.

The literal variadic append bound omits argument count. This implementation
takes O(m log(n+1)) worst-case work for m arguments and n finite pairs, or
O(log(n+1)) for two arguments, rather than claiming an impossible bound
independent of m. Cyclic-chain indexed updates copy a finite prefix in O(k+1).
The complexity analysis assumes unit-cost arithmetic and allocations, as in
the sequence model; it is not a wall-clock guarantee. The `srfi-101` feature
is advertised because the unrestricted bound cannot account for even reading
all m arguments. This is a specification qualification, not an upstream
erratum or a claim that the literal bound is met. See the
[algorithm and test analysis](https://github.com/vidjuheffex/ocotillo/blob/main/tests/srfi101/measured-sequence.md).
