# Libraries

Ocotillo supports standard Scheme libraries, SRFIs, its own extensions,
and external libraries:

- **R7RS-small:** all sixteen library declarations are present.
- **R7RS-large edition libraries:** 39 names selected by the published
  Red and Tangerine ballots are available: `(scheme
  list)`, `(scheme comparator)`, `(scheme hash-table)`, `(scheme set)`, `(scheme sort)`, `(scheme bitwise)`, `(scheme
  box)`, `(scheme division)`, `(scheme generator)`, `(scheme list-queue)`,
  `(scheme bytevector)`, `(scheme vector)`, `(scheme charset)`, `(scheme text)`, `(scheme lseq)`, `(scheme stream)`, `(scheme ilist)`, `(scheme rlist)`, `(scheme ideque)`, `(scheme ephemeron)`, `(scheme fixnum)`, `(scheme regex)`, `(scheme flonum)`, `(scheme mapping)`, `(scheme mapping hash)`, `(scheme show)`, and the thirteen individual
  `(scheme vector base/s8/u8/s16/u16/s32/u32/s64/u64/f32/f64/c64/c128)` names.
  The generator facade re-exports SRFI 158; the historical SRFI 121 interface is also available.
  The list-queue facade re-exports SRFI 117 over mutable pairs; the bytevector facade extends the
  canonical base bytearray procedures with R6RS numeric/encoding operations
  and R7RS-small `bytevector-copy!` order. The box and division interfaces
  re-export SRFI 111 and 141; other facades re-export SRFI 1, 14, 41, 101, 113, 115, 116, 124, 125, 127, 128, 132, 134, 151,
  133, 135, 143, 144, 146, 159, and 160. Ordinary vectors hold arbitrary Scheme values; typed numeric
  vectors have separate libraries and storage. `(scheme division)` covers
  exact integers and finite inexact integral floats. Other adopted targets
  are not yet implemented at their standard library names.
- **Other bundled SRFIs:** available under their declared `(srfi ...)` names,
  with some partial implementations; bundling does not imply WG2 adoption.
- **Ocotillo extensions:** `(scheme python)`, `(ocotillo keywords)`,
  `(net fetch)`, and `(concurrency futures)` are not standard libraries. Python module imports
  and bidirectional interoperability are described in [Scheme and Python](python.md).
- **External libraries:** [Akku packages](repl.md#akku-packages),
  [installed Python distributions](packaging.md) and libraries on the search
  path are separate from the bundled inventory; compatibility depends on
  their source and dependencies.

`(ocotillo keywords)` extends the withdrawn SRFI 177 with the first-class
`apply/kw` procedure for dynamic keyword application. The three SRFI 177
forms and `apply/kw` are also re-exported by `(scheme python)`.

The 50 bundled SRFI families expose 81 import names: SRFI 275
has five (URI, IRI, path, normalization and utilities), and SRFI 135 has
its alternative `(srfi 135 texts)` name, SRFI 146 has the ordered and
hash mapping libraries, SRFI 159 has five formatting libraries, SRFI 166
has six formatting libraries, SRFI 160 has
thirteen and SRFI 211 has five, with no
aggregate `(srfi 160)` or `(srfi 211)` library. `(scheme vector)` re-exports
ordinary-vector SRFI 133, not an aggregate of the thirteen SRFI-160 numeric
facades.

See the [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/) for individual libraries, signatures,
examples and implementation notes, and [R7RS status](r7rs.md) for language status.

## Yellow syntax and multiple values

These libraries are opt-in SRFI interfaces, not a claim of complete Yellow
Edition conformance. Import replacement syntax explicitly: exclude `cond`
from `(scheme base)` when importing SRFI 61 unprefixed, and exclude `define`
when importing SRFI 219 unprefixed, or use renamed imports.

| Library | Interface |
| --- | --- |
| [(srfi 8)](https://srfi.schemers.org/srfi-8/) | `receive` binds multiple values to lambda-style formals. |
| [(srfi 26)](https://srfi.schemers.org/srfi-26/) | `cut` and `cute` specialize arguments; `cute` evaluates fixed expressions at construction. |
| [(srfi 31)](https://srfi.schemers.org/srfi-31/) | `rec` creates recursive expressions and procedures. |
| [(srfi 61)](https://srfi.schemers.org/srfi-61/) | `cond` adds producer/guard/receiver clauses. |
| [(srfi 219)](https://srfi.schemers.org/srfi-219/) | `define` supports nested procedure headers. |
| [(srfi 195)](https://srfi.schemers.org/srfi-195/) | Mutable boxes of zero or more values, with fixed arity and indexed access. |
| [(srfi 210)](https://srfi.schemers.org/srfi-210/) | Multiple-value application, collection, assignment and composition. |

```scheme
(import (scheme base) (srfi 8) (srfi 26) (srfi 31)
        (srfi 195) (srfi 210)
        (rename (srfi 61) (cond cond61))
        (rename (srfi 219) (define define219)))

(receive (a b) (values 40 2) (+ a b)) ; 42
((cut + <> 2) 40)                    ; 42
(define219 ((adder x) y) (+ x y))
((adder 40) 2)                       ; 42
(define b (box 40 2))
(box-arity b)                        ; 2
(apply/mv + (unbox b))               ; 42
(list/mv 1 (values 2 3))             ; (1 2 3)
```

The four common box procedures are identical across SRFI 111, SRFI 195
and `(scheme box)`. The latter two original four-procedure interfaces do
not export the new introspection procedures; import SRFI 195 for those.
The box uses a record containing mutable vector storage. Whole-box updates
require the original arity, and unboxing returns the stored values using
existing multiple-value machinery. No reader extension or specialized
zero-allocation multiple-value representation is promised.

The historical `(srfi 121)` interface exposes the earlier generator
procedure subset; SRFI 158 remains the canonical implementation and adds
later operations and accumulators. The new syntax and box suites exercise
specification examples and regression cases, not exhaustive upstream
conformance certification. Existing tail-call and macro-expansion
limitations still apply.

## Imports

Consumer projects depend on this Python package, but Scheme imports stay clean:

```scheme
(import (scheme base)
        (srfi 64))
```

There is no extra bundle namespace in Scheme source.

`.sld` and `.scm` files are read as Scheme source automatically. The base
language, SRFIs, and optional libraries must be imported explicitly:

```scheme
(import (scheme base))
(import (srfi 1))
(import (srfi 8))
(import (srfi 26))
(import (srfi 31))
(import (rename (srfi 61) (cond cond61)))
(import (rename (srfi 219) (define define219)))
(import (srfi 14))
(import (srfi 18))
(import (srfi 27))
(import (srfi 28))
(import (srfi 41))
(import (srfi 48))
(import (srfi 64))
(import (srfi 69))
(import (scheme rlist)) ; SRFI 101, with prefixed names
(import (srfi 111))
(import (srfi 113))
(import (srfi 115))
(import (srfi 116))
(import (srfi 117))
(import (srfi 121))
(import (srfi 124))
(import (srfi 125))
(import (srfi 127))
(import (srfi 128))
(import (srfi 132))
(import (srfi 133))
(import (srfi 134))
(import (srfi 139))
(import (srfi 141))
(import (srfi 143))
(import (srfi 144))
(import (srfi 146))
(import (srfi 146 hash))
(import (srfi 135))
(import (srfi 151))
(import (srfi 152))
(import (srfi 158))
(import (srfi 159)) ; legacy symbol-named formatting state
(import (srfi 166)) ; hygienic formatting state
(import (srfi 160 f32))
(import (srfi 170))
(import (srfi 177))
(import (ocotillo keywords))
(import (srfi 180))
(import (srfi 190))
(import (srfi 192))
(import (srfi 195))
(import (srfi 210))
(import (srfi 211 identifier-syntax))
(import (srfi 275 uri))
(import (srfi 275 iri))
(import (srfi 275 path))
(import (srfi 275 normalize))
(import (srfi 275 utils))
(import (scheme write))
(import (scheme inexact))
(import (scheme read))
(import (scheme file))
(import (scheme load))
(import (scheme eval))
(import (scheme r5rs))
(import (net fetch))
(import (concurrency futures))
(import (scheme repl))
(import (scheme char))
(import (scheme cxr))
(import (scheme python))
```

`import` also supports R7RS-style import sets for Scheme libraries and
Python modules:

```scheme
(import (only (srfi 64) test-begin test-end test-equal))
(import (rename (srfi 177) (call/kw call-with-keywords)))
(import (prefix json json-))
```

Scheme libraries declare their public surface with R7RS-shaped
`(define-library ...)` and `(export ...)` forms. The import layer installs both
value exports and macro exports into the caller, so SRFI macros live with their
SRFI modules.

Python modules import the same way, and `(scheme python)` adds the dot
syntax. See [Scheme and Python](python.md).

### Library declarations and `include`

Supported library clauses are `export`, `import`, `begin`, `include`,
`include-ci`, `include-library-declarations`, and `cond-expand`. `include`
splices source forms from files relative to the containing `.sld` or `.scm`
file before compilation. This is source composition, not module import; use
`import` when you want another compiled library/module. `include-ci` folds
identifier case (not strings or characters) in the included forms.

`include`, `include-ci`, and `cond-expand` also work in programs, at top level
and in bodies. Feature requirements can test feature identifiers from
`(features)` (`r7rs`, `ratios`, `full-unicode`, `ocotillo`, `python`, `srfi-1`,
the OS and CPU, ...), `(library (srfi 1))`, and `and`/`or`/`not`.
SRFI 101 and SRFI 133 advertise `srfi-101` and `srfi-133`, respectively.
Library-based detection also works for both standard SRFI names and facades.

In the browser REPL the OS and CPU are `emscripten` and `wasm32`, so
`(cond-expand (emscripten ...) (else ...))` tells the browser from the
desktop in code that is compiled there, such as what is entered at the
REPL. The libraries that come with Ocotillo
are compiled when the REPL is built, on the machine that builds it, and a
`cond-expand` in one of them has chosen for that machine.

### `(scheme load)`

`(scheme load)` lets a program compute a filename at runtime and evaluate
the Scheme source in that file.

```scheme
(import (scheme base) (scheme load))
(define level "forest")
(load (string-append "levels/" level ".scm"))
```

`load` reads UTF-8 source and evaluates each form in order. Relative filenames
resolve from the process working directory. Definitions and macros are
available in the importing program, library, or REPL after the load.
To select a different top-level environment, pass a specifier obtained there
from `(interaction-environment)` in `(scheme repl)` as the second argument.

### `(scheme eval)`

`(scheme eval)` evaluates an expression or definition held as data.

```scheme
(import (scheme base) (scheme eval) (scheme repl))
(eval '(* 6 7) (environment '(scheme base)))                ; 42
(eval '(define answer 42) (interaction-environment))        ; defines answer here
```

`(environment import-set ...)` makes a new environment each time, holding
only what the import sets name. Definitions evaluated in one stay in it, and
it's released once nothing uses it. `(interaction-environment)` is the
importing program, library or REPL. The expression is compiled the way source
text is, so it can be anything a program can write, and the datum has to be
one the reader can produce. Other objects inside it, such as records and
closures, generally fail to compile.

### `(scheme r5rs)`

`(scheme r5rs)` exports the R5RS names, including `exact->inexact` and
`inexact->exact`, `eval`, `load`, `interaction-environment`,
`(scheme-report-environment 5)` and `(null-environment 5)`. The last two make
a new environment each time: the first has the `(scheme r5rs)` bindings and
the second only the syntax. `transcript-on` and `transcript-off` aren't
provided.

### `(net fetch)` and `(concurrency futures)`

[Scheme Fetch](fetch.md) documents HTTP requests and running them on futures.

## Library implementation structure

The SRFI modules are written as Scheme libraries using a single
`(define-library ...)` form. Base dependencies are declared in the library's
own `(import (scheme base))` clause; no duplicate top-level base import is
required. Runtime procedures and macro surfaces are implemented in Scheme
source and exported from the owning SRFI module. The reader, the expander,
the compiler, and the `Pair` runtime are Python.

### SRFI 101 complexity caveats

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
[algorithm and test analysis](../tests/srfi101/measured-sequence.md).

### SRFI 124 ephemerons

Native mutable/immutable pairs, records, mutable strings and ephemerons
have stable object identity and private key-owned conditional storage.
Their key/datum cycles can be reclaimed by normal cyclic GC while a
reachable ephemeron observes the broken association. Dead ephemerons
normally detach their datums from surviving keys; a datum retaining its
own ephemeron can delay detachment. Python vectors, bytevectors, other
foreign or immediate keys, and logical random-access pair locations use
the nonbreaking fallback permitted by SRFI 124. There is no promise that
an eligible ephemeron breaks, or when it breaks. This withdrawn Red Edition
interface does not implement the broader SRFI 254 guardian contract.

### SRFI 115 regular expressions

The portable Thompson NFA shares the existing SRFI 14 character sets.
Unicode 17 data supplies simple case-fold equivalence classes and extended
grapheme boundaries. String indices are scalar indices; repeated searches
retain their selected bounds. Optional patterns preserve distinct capture
histories, support numbered and named backreferences, prioritize greedy
and lazy forks, and validate fixed-width look-behind. Ordinary patterns
retain the Thompson NFA. Backreferences can require substantially more
time and memory than regular matching; deeply nested patterns remain
subject to Python's recursion limit. Nonstandard list captures are not
supported in extended patterns. The three optional feature identifiers
are advertised. As in the published
examples and upstream suite, whitespace includes tab and newline (the
Unicode category description alone would exclude them). Character set
properties follow the host Unicode database; case-fold and grapheme data
are pinned to Unicode 17.0.

### SRFI 144 flonums

Python binary64 floats are the flonum type. Elementary functions use the
standard library; IEEE special cases are handled explicitly. Fused
multiply-add has an exact-rational fallback on Python 3.12; remquo returns
three signed quotient bits. Bessel functions use portable numerical
algorithms with no native extension. The numerical oracle tests roots,
turning points, the series/asymptotic transition, orders through 1000,
subnormals, overflow and arguments through 1e308 against 85-digit reference
values. They use a relative tolerance of 1e-10, not an exhaustive proof of
correct rounding. Very large orders comparable to their arguments can
require long recurrence evaluations. When the host provides `math.fma`,
Ocotillo uses it and advertises `fl-fast-fl+*` on any operating system or
architecture. The runtime constant and compile-time feature share the same
capability decision. This is a policy about the relative cost of Scheme
procedure calls, not a guarantee of a hardware instruction or identical
timings for every input and host library. Without `math.fma` (including
Python 3.12 and the current browser runtime), exact-rational fused
arithmetic is retained without the speed flag. The focused portability CI
measures compiled Scheme calls; see `tests/test_fma_performance.py`.

### SRFI 146 mappings

The two mapping types are disjoint. Ordered mappings use immutable AVL
nodes with cached size and height; ordinary updates and lookup follow
logarithmic tree paths, as do predecessor, successor, split and range
selection. Joining ordered subtrees shares their unchanged structure.
The ordered constructors and monotone map build balanced trees directly
from validated sorted input. Hash mappings use bitmap-indexed persistent
HAMTs with portable 64-bit hash codes and comparator-based collision
buckets. Colliding keys may require a linear scan of their bucket.
Both interfaces share one higher-level implementation. Linear-update
procedures are purely functional and callers must use their results.
Multiple-map operations require identical key comparator objects,
except equality returns false for distinct comparators and explicit
catenation may build under a different comparator. Keys must remain
stable. Mapping and hashmap comparators can be registered explicitly
with SRFI 128; importing the libraries does not register them globally.
Set-like mapping comparisons are subset tests, distinct from a mapping
comparator's lexicographic ordering. No new dependencies are required.

### SRFI 159 and SRFI 166 formatting

The Tangerine `(scheme show)` facade re-exports SRFI 159, not SRFI 166.
The two SRFIs share one streaming formatting engine and the portable
Chibi formatting algorithms (license in `ocotillo/srfi/166.LICENSE`).
SRFI 159's state macros resolve symbol names; SRFI 166's state variables
are distinct first-class objects, with lexical binding and optional
immutability. Forks isolate their state and scoped updates restore
the bound variables. Each show invocation has its own state.

SRFI 159 retains its binary SI-prefix default, fixed-point behavior
for small values, and legacy numeric/comma argument convention.
SRFI 166 supplies the newer decimal default, shared-structure variants,
Unicode and color formatters. Numeric rounding uses exact arithmetic
and decimal notation for binary64 decimal formatting. Terminal widths
use the host Unicode database; ANSI SGR sequences are zero-width.
Columns stream through the existing SRFI 158 coroutine backend (desktop
threads and WebAssembly stack switching); truncation escapes within the
active formatter execution. Private adapters do not claim SRFI 130 or
SRFI 165 availability. No new external dependencies are required.

Both published interfaces and their sublibraries are present. The upstream
suites, edition-specific state tests and browser smoke checks exercise the
same engine. Additional regression tests cover character wrapping across
output chunks, blank lines, double-width padding, invalid ellipsis widths,
fixed-width numeric fallback, nested ANSI attributes, and file lifetime
on lazy truncation. Padding uses ordinary spaces when the chosen character
cannot fill the exact remaining column count. Terminal widths follow the
host database, not an individual terminal's font or rendering behavior.
