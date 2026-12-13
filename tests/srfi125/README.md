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
contract suitable for testing against another implementation.
