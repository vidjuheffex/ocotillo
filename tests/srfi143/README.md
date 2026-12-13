# SRFI 143

The upstream Chibi harness is from the official SRFI 143 repository,
commit 267694cf8e9be0b55b377fbdd1591d1c23d1a498, path srfi-143/chibi-test.scm, Git blob 659b53f310426fe455c83c175fc1d91b3c74816a.
The original fixture is preserved; the harness adapts it to SRFI 64.
Tests 163 and 167 use indices greater than the chosen fixnum width,
which are errors in the final specification; the adapter checks the
required errors rather than the old reference implementation's behavior.
See the official [specification and MIT notice](https://srfi.schemers.org/srfi-143/srfi-143.html).
