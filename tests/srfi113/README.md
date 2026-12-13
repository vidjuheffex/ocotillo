# SRFI 113 conformance

The original MIT-licensed `sets-test.scm` is pinned to
[upstream commit de90feff673071262bbc78122c4190245bd1c6df](https://github.com/scheme-requests-for-implementation/srfi-113/blob/de90feff673071262bbc78122c4190245bd1c6df/sets/sets-test.scm)
and verified by its Git blob hash. See COPYING.

The test adapter changes only the Chicken test interface, flattening
test-group scopes for interleaved definitions and expressions, explicitly
selecting/restoring the four test-comparator scopes, and using SRFI 128
instead of the obsolete comparator shim. Assertions are retained.

`contracts.scm` adds key identity and multiplicity, hashless comparator
fallback, nested keys, collision-heavy sets, deep count arithmetic, aliasing
and guard checks. `portable.scm` runs unchanged in Ocotillo and Gauche;
the independent fixture checks results, not iteration order or the identity
of linear-update return values.
