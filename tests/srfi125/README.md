# SRFI 125 conformance

`tables-test.sps` is the unchanged MIT-licensed upstream suite from
[SRFI 125 commit d80d0e954480983b3e60c40041f3d0bec366e0ba](https://github.com/scheme-requests-for-implementation/srfi-125/blob/d80d0e954480983b3e60c40041f3d0bec366e0ba/tables-test.sps),
written by William D Clinger (2015). The complete copyright and permission
notice is in the file.

The test adapter verifies the pinned Git blob, substitutes the equivalent
SRFI 125 copy operation for the one SRFI 126 dependency, and omits three
assertions which combine tables with incompatible equality predicates.
That use is an error under the final SRFI. These are not implementation
expected failures. All other upstream assertions, including the glass-box
immutability and duplicate-key checks, are required to pass.

`contracts.scm` independently exercises comparison domains, collisions,
identity keys, legacy APIs, optional arguments, mutations, result types,
and rejection of invalid operations. `portable.scm` is a smaller standalone
contract run unchanged by Ocotillo and Gauche in CI. It checks
numeric, case-insensitive, structural and collision-heavy keys along with
set operations, traversal and copies. CI installs Gauche from Debian 13
in an isolated container and logs its version. The comparison intentionally
checks results and equality/hash relationships, not particular hash integers.

The initial independent run on Gauche 0.9.15-p2 failed the raw
exact-rational/inexact-float numeric hash contract. Gauche's numeric hash
uses different branches for rational and floating-point values. The common
fixture therefore explicitly normalizes its finite-real hash input with
`exact` to provide a valid custom comparator on both implementations.
`numeric-hash-probe.scm` separately reports the native behavior without
normalizing it. Ocotillo's tests require that probe to report OK and also
test native numeric hash-table lookup directly. The Gauche observation is
not a passing assertion; a divergence is logged, not concealed by a
version-specific skip. Other portable fixture assertions remain mandatory.

To run the common fixture locally with Gauche installed:

```sh
gosh -r7 tests/srfi125/numeric-hash-probe.scm
gosh -r7 tests/srfi125/portable.scm
```
