# SRFI 64 conformance fixtures

`srfi-64-test.scm` is the unchanged upstream meta-test suite, contributed by Donovan Kolbly, from
[SRFI 64 commit 2d6a9fc514050f75802ef0003cfbf4846602a3ee](https://github.com/scheme-requests-for-implementation/srfi-64/blob/2d6a9fc514050f75802ef0003cfbf4846602a3ee/srfi-64-test.scm).
See COPYING for the MIT license. The Python adapter requires two assertions
marked expected failures upstream to pass, without altering the assertions
or the pinned file. They cover skipped-group counts and the evaluation of
skip selectors during test-apply.

`contracts.scm` checks additional standard behavior and Ocotillo extensions.
`portable.scm` exercises a common portable contract independently with
Ocotillo and Guile, not implementation-specific output formatting.
