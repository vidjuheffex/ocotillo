# Standards & Compatibility

Ocotillo targets R7RS Scheme on Python, including the published R7RS-large
edition library names. Library availability is not a claim of complete
standards conformance.

## At a glance

| Standard | Status |
| --- | --- |
| R7RS-small | All 16 library declarations available |
| Red Edition | All published library names available |
| Tangerine Edition | All published library names available |
| Yellow Edition | All 12 features in the Yellow checklist available |

<!-- SRFI COUNTS -->

The [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/)
lists public exports, official specifications and implementation notes.
See [Using libraries](libraries.md) for imports and examples.

## R7RS-large progress

The matrix tracks the published [Red Edition](https://small.r7rs.org/wiki/RedEdition/)
and [Tangerine Edition](https://github.com/johnwcowan/r7rs-work/blob/master/TangerineEdition.md)
ballots and the Yellow features listed in the
[Scheme portability guide](https://docs.scheme.org/guide/r7rs-portable/).
The detailed matrix is maintained in the
[README](../README.md#r7rs-large-progress).

<!-- R7RS-LARGE MATRIX -->

Tangerine supersedes SRFI 121 with SRFI 158 for `(scheme generator)`.
Its string-library ballot did not reach a final result: SRFI 152 is available,
but there is no adopted `(scheme string)` facade. The `(scheme show)` facade
follows the adopted SRFI 159; SRFI 166 is separately available.
See [Using libraries](libraries.md#import-a-library) for opt-in SRFI imports.

## Known limitations

### XML and HTML

The [XML libraries](libraries.md#process-xml-and-html) use Scheme lists and
the SXML symbols `@` and `@@`. Readers that reject a bare `@` can spell
these symbols `|@|` and `|@@|`. Use `sxml:aux-list-u` for documents
where `@@` follows `*TOP*` directly. The fast normalized accessors expect
an attribute list before the auxiliary list.

By default, SSAX indexes internal ID declarations, ignores external DTDs
and XLink traverses documents in memory. Explicit document loads require
[a scoped loader](libraries.md#load-linked-documents-and-dtds). External
DTD support reads ID declarations only. Parameter entities and general
DTD validation are outside its scope. SSAX reports parser errors using
R7RS errors and sends warnings to the current error port.

The bundled file and HTTP(S) helpers buffer UTF-8 text. In the browser,
Fetch is subject to CORS and can follow redirects before Scheme sees the
response. Use a local mapping when every destination must be approved
before a request. See the [Fetch limitations](fetch-futures.md).

### Scheme and runtime

| Area | Compatibility or portability caveat |
| --- | --- |
| Continuations | `call/cc` is escape-only. Invoking a continuation after its dynamic extent or from another thread raises `ContinuationError`. Re-entrant continuation-based coroutines are unsupported; [SRFI 158](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi158/) provides another coroutine mechanism. |
| Tail calls | Self, mutual and higher-order tail calls are optimized, but full proper tail recursion is not guaranteed: the procedure passed to `call/cc`, keyword calls and certain calls to procedures rebound with `set!` can retain Python stack frames. See [compiler internals](internals.md#what-the-compiler-emits). |
| Recursion | The compiler can loop over [direct self calls in the second argument of a final `cons`](internals.md). Other non-tail recursion remains bounded by the host Python stack. Standalone programs raise the recursion limit to at least 100,000. Embedded sessions respect the host limit. WebAssembly has its own stack constraints. |
| Numeric operations | Arithmetic and equality can accept nonnumeric Python operands instead of rejecting them. Integer division accepts exact integers and finite inexact integral floats, not the full numeric tower. |
| Ports | Direct Python reads bypass the buffer used by Scheme's `peek-char` and `peek-u8`. `read-line` also accepts a nonstandard prompt argument. |
| Time | `current-second` approximates TAI with Unix time plus 37 seconds when the host lacks a TAI clock; that offset must track leap seconds. |
| Threads (SRFI 18) | Desktop threads and cooperative tasks in JSPI-capable browsers. Forced termination of a running thread is unsupported. |
| Isolated workers (`(ocotillo workers)`) | Experimental. CPython 3.14 uses subinterpreters and 3.12–3.13 use spawned processes. The REPL requires JSPI and nested Web Workers. [Embedded Pyodide apps](fetch-futures.md#embedding-browser-workers) register their own Worker factory. Only named exports and transferable data are supported. |
| Futures (proposed SRFI 290 revision) and `(ocotillo executors)` | `future-on-ready!` is experimental and outside the published draft. Desktop threads or [cooperative browser tasks](fetch-futures.md#browser-scheduling) with JSPI. Continuation escape is supported within a job or scope. Re-entry after return is unsupported. |
| Macro facilities (SRFI 211, 213) | Import `(srfi 211)` or any of its eleven sublibraries. The `srfi-211` feature is available. SRFI 213 supports lookup across all transformer protocols, including syntactic closures. |
| SRFI 64 | Source-file and source-line result properties are not yet supplied. |
| Hash tables (SRFI 125) | Capacity hints are ignored; weak, ephemeral and thread-safe table options raise errors. |
| Random-access lists (SRFI 101) | Binary append is logarithmic; the published unrestricted variadic bound omits the number of arguments. [Complexity notes](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi101/). |
| Ephemerons (SRFI 124) | Eligible native objects support GC-owned conditional associations; other keys use the specification's permitted nonbreaking fallback. SRFI 254 guardians are not implemented. [Ephemeron notes](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi124/). |

For additional library-specific behavior, see the corresponding
[API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/) page.
[Python interoperability](python.md) explains host data representations and
extensions. [Fetch, Futures & Executors](fetch-futures.md) covers networking and concurrency,
including browser restrictions.
