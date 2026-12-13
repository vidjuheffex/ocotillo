# SRFI 41 tests

Pinned R7RS test port from Chibi-Scheme f4e6258c44a49fb58d91386c48f7de05c0dc7fd0, `lib/srfi/41/test.sld`, Git blob 6cd2df20bfd3f91dbe94a3ba7740c95a45aa02f8. The MIT notice is in the original fixture; Chibi's BSD notice is in COPYING. The adapter changes only the harness/imports and invokes the original test procedure. Additional contracts cover independent forcing, memoization and long lazy chains.
