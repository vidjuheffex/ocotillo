# Standards & Compatibility

Ocotillo targets R7RS Scheme on Python, including the published R7RS-large
edition library names. Library availability is not a claim of complete
standards conformance.

## Extension imports

Ocotillo bundles its implementation-specific libraries under `(ocotillo ...)`.
When upgrading from 0.12.x or earlier, replace these names wherever your
project names a library. The exports are unchanged.

| Previous import | New import |
| --- | --- |
| `(scheme python)` | [`(ocotillo python)`](python.md) |
| `(concurrency futures)` | [`(ocotillo futures)`](fetch-futures.md#futures) |
| `(net fetch)` | [`(ocotillo fetch)`](fetch-futures.md#fetch) |

Update `import` forms, `cond-expand` library checks and quoted names passed
to `environment`. The old names have no aliases. If a Python host imports
compiled Scheme modules directly, use `ocotillo_python`, `ocotillo_futures`
and `ocotillo_fetch` respectively.

## At a glance

| Standard | Status |
| --- | --- |
| R7RS-small | All 16 library declarations available |
| Red Edition | All published library names available |
| Tangerine Edition | All published library names available |
| Yellow Edition | Partial syntax and multiple-value support |

<!-- SRFI COUNTS -->

The [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/)
lists public exports, official specifications and implementation notes.
See [Using libraries](libraries.md) for imports and examples.

## R7RS-large progress

The matrix tracks the published [Red Edition](https://small.r7rs.org/wiki/RedEdition/)
and [Tangerine Edition](https://github.com/johnwcowan/r7rs-work/blob/master/TangerineEdition.md)
ballots and the emerging Yellow Edition, using the
[Scheme portability guide](https://docs.scheme.org/guide/r7rs-portable/) as a
cross-reference. The same detailed matrix is maintained in the
[README](../README.md#r7rs-large-progress).

<!-- R7RS-LARGE MATRIX -->

Tangerine supersedes SRFI 121 with SRFI 158 for `(scheme generator)`.
Its string-library ballot did not reach a final result: SRFI 152 is available,
but there is no adopted `(scheme string)` facade. The `(scheme show)` facade
follows the adopted SRFI 159; SRFI 166 is separately available.
See [Using libraries](libraries.md#import-a-library) for opt-in SRFI imports.

## Known limitations

| Area | Compatibility or portability caveat |
| --- | --- |
| Continuations | `call/cc` is escape-only. Invoking a continuation after its dynamic extent or from another thread raises `ContinuationError`. Re-entrant continuation-based coroutines are unsupported; [SRFI 158](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi158/) provides another coroutine mechanism. |
| Tail calls | Self, mutual and higher-order tail calls are optimized, but full proper tail recursion is not guaranteed: the procedure passed to `call/cc`, keyword calls and certain calls to procedures rebound with `set!` can retain Python stack frames. See [compiler internals](internals.md#what-the-compiler-emits). |
| Recursion | Non-tail recursion remains bounded by the host Python stack. The runtime raises the Python recursion limit to 100,000; WebAssembly has its own stack constraints. |
| Numeric operations | Arithmetic and equality can accept nonnumeric Python operands instead of rejecting them. Integer division accepts exact integers and finite inexact integral floats, not the full numeric tower. |
| Ports | Direct Python reads bypass the buffer used by Scheme's `peek-char` and `peek-u8`. `read-line` also accepts a nonstandard prompt argument. |
| Time | `current-second` approximates TAI with Unix time plus 37 seconds when the host lacks a TAI clock; that offset must track leap seconds. |
| Threads (SRFI 18) | Forced termination of a running thread is unsupported. |
| Macro facilities (SRFI 211, 213) | SRFI 211 is partial: ten sublibraries are available, but the complete `srfi-211` feature is not advertised. SRFI 213 lookup supports low-level, syntax-case, explicit-renaming, implicit-renaming and Lisp transformers. Syntactic closures remain unavailable. |
| SRFI 64 | Source-file and source-line result properties are not yet supplied. |
| Hash tables (SRFI 125) | Capacity hints are ignored; weak, ephemeral and thread-safe table options raise errors. |
| Random-access lists (SRFI 101) | Binary append is logarithmic; the published unrestricted variadic bound omits the number of arguments. [Complexity notes](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi101/). |
| Ephemerons (SRFI 124) | Eligible native objects support GC-owned conditional associations; other keys use the specification's permitted nonbreaking fallback. SRFI 254 guardians are not implemented. [Ephemeron notes](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi124/). |

For additional library-specific behavior, see the corresponding
[API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/) page.
[Python interoperability](python.md) explains host data representations and
extensions. [Fetch & Futures](fetch-futures.md) covers networking and concurrency,
including browser restrictions.
