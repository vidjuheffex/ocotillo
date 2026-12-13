# SRFI 134 tests

The upstream suite is pinned to the official SRFI 134 repository commit 287fb12c08e76a0e855b7991ff9ebf9d5817fa09,
`srfi-134-tests.scm`, Git blob bdbb11a183f384fa3e8dcecc3abbc63733c968d4. Its harness is adapted
to SRFI 64 and the R7RS import set without changing the assertions.
The reference implementation's MIT copyright and license are retained
in the library source.

The basic two-stream representation is adapted from the official
`srfi/134.sld` at the same commit (7ad9695f3480bac551041911cadce1a9e91cfd45). Higher-level
operations use eager callbacks, fresh list conversion, shortest-input
zip, and a single predicate pass for span. The additional contracts
exercise persistent histories, callback order and multiplicity, mutable
list isolation, false-only Scheme truth, and empty/end cases.
