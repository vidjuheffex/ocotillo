<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="web/assets/logo-dark.png">
    <img src="web/assets/logo.png" alt="Ocotillo" width="224">
  </picture>
</h1>

<p align="center">
  An R7RS Scheme that compiles to Python.
  <a href="https://vidjuheffex.github.io/ocotillo/">Try it in your browser.</a>
  <a href="https://vidjuheffex.github.io/ocotillo/docs/">Documentation.</a>
</p>

## What it is

Ocotillo is a Scheme for the Python runtime. It has declarations for all
sixteen R7RS-small libraries, hygienic macros, tail-call optimization, and
partial R7RS-large support. A Scheme library is a Python module, so Scheme
imports Python packages and Python imports Scheme libraries directly.
The Python compiler can also [target JavaScript](docs/javascript-experiment.md)
ahead of time. Its standalone ES modules run in browsers and Node without
Python or a Scheme interpreter.

## How it works

Ocotillo reads one top-level form at a time, expands its macros, and compiles
the result to Python. A procedure becomes a `def` and a loop becomes a
`while`, so this Scheme

```scheme
(define (sum-to n)
  (let loop ((i 0) (acc 0))
    (if (= i n) acc (loop (+ i 1) (+ acc i)))))
```

compiles to this Python:

```python
def sum__to(n):
    i = 0
    acc = 0
    while True:
        if i == n:
            return acc
        i, acc = (i + 1, acc + i)
```

The reader, expander, compiler and runtime are Python. The libraries are
Scheme source. Each is compiled the first time a program imports it and
cached. Tracebacks, debuggers and profilers show the Scheme file and line
of a program, and the generated Python of a library loaded from the cache.

## Install

Ocotillo needs Python 3.12 to 3.14.

```sh
pip install ocotillo-scheme
ocotillo                  # start the REPL
ocotillo hello.scm        # run a program
```

The distribution is named `ocotillo-scheme`, and the package and the command
are `ocotillo`. `uvx ocotillo-scheme` runs the command without installing it.
The `ocotillo` distribution on PyPI is another project with a package of the
same name, so the two can't share an environment.

A program imports the libraries in the `.sld` files beside it, and nothing
has to be built first. [The command and the REPL](docs/repl.md) covers
projects, where libraries are looked for, and where they're compiled to.

## Editor support

Start the Ocotillo language server with `ocotillo lsp`. It uses
Ocotillo's own reader, expander and binding identities to provide hover,
definitions, references, completion, signature help and diagnostics for
Scheme, including source-visible Python APIs. See the
[language server guide](docs/lsp.md) for Emacs/Eglot setup and limitations.

The debugger uses `ocotillo dap` with the optional debugpy package. It
supports source breakpoints in programs, libraries and included fragments,
stepping, Scheme-named stack frames and variables, and mixed Python/Scheme
execution. See the [debugger guide](docs/debugger.md) for Emacs/Dape setup
and the supported scope.

## Using Python

Import `(ocotillo python)` to reach into Python with dots:

```scheme
(import (scheme base) (ocotillo python))

(.upper "abc")                          ; a method            => "ABC"
(math..floor 3.5)                       ; a name in a module  => 3
(define level (pathlib..Path "levels/forest.scm"))
level.suffix                            ; an attribute        => ".scm"
```

The dot syntax applies only in the program or library that imports it.
Elsewhere `point.x` is an ordinary identifier, as in R7RS.

A Python module also imports like a Scheme library:

```scheme
(import (only os.path basename)
        (prefix json json-))

(basename "levels/forest.scm")          ; => "forest.scm"
(json-dumps (make-dict "level" 4))      ; => "{\"level\": 4}"
```

To [embed Scheme in Python](docs/python.md#using-scheme-from-python), load a
program and use its definitions by their Scheme names. Each session owns
its top level and Scheme library instances.

```python
import ocotillo

scheme = ocotillo.load(source="""
    (import (scheme base))
    (define (calculate-total a b) (+ a b))
""")
assert scheme["calculate-total"](10, 20) == 30
assert ocotillo.eval("(+ 10 20)") == 30
```

Python can also import a Scheme library by name once it has
imported `ocotillo`:

```python
import ocotillo
import shapes  # compiles src/shapes.sld the first time

shapes.area(3, 4)  # => 12
```

The project's `pyproject.toml` says where its libraries are:

```toml
[tool.ocotillo]
library-path = ["src"]
```

A Scheme name that Python can't write gets a Python spelling: `count-down` is
`count__down` and `null?` is `null_Zq_`.
[Scheme and Python](docs/python.md) has the full rules, the conversion
helpers for Python lists, tuples and dictionaries, and keyword arguments.

## Scheme classes

[Classes](docs/library-guides/ocotillo_classes.md) support single inheritance,
interfaces and first-class class values. Constructors and methods are separate
procedures. The parent can be a class name, a parameter or an expression
that selects a class. A class can also inherit from a Python type. Python callers
can invoke its Scheme methods directly, including overrides.

```scheme
(import (scheme base) (ocotillo classes))
(define-class (point x y) (<root>)
  (ivars (public x x) (public y y))
  (methods (move! (dx dy) (set! x (+ x dx)) (set! y (+ y dy)))))
(define p (make-point 10 20))
(move! p 5 0)
(point-x p)                   ; 15
(eq? (object-class p) point)   ; #t
```

## Creating and distributing Scheme libraries

Generate [API documentation](docs/libraries.md#generate-an-api-reference)
from `;;>` comments with `ocotillo docs --source src --output docs/reference`.
The bundled `(chibi scribble)` and `(ocotillo scribble)` libraries support
SXML processing and Markdown, HTML and XML output.

Package reusable Scheme libraries in Python wheels and install them with
`pip` or `uv`. Declare their source directories using the
`ocotillo.library_sources` entry-point group (Ocotillo 0.9.2 and later),
and both the runtime and language server discover them without loading
provider Python code. See the [packaging guide](docs/packaging.md) for a
complete example, publishing to PyPI and editable-install configuration.

[Run the frame clock example](docs/packaging.md#run-the-frame-clock-example)
to build a wheel and use the same Scheme procedure from Python, a Qt
desktop app and a local HTTP server.

## Using Akku packages

Programs and the REPL import the R7RS libraries that
[Akku](https://akkuscm.org) installs. From an Akku project:

```sh
akku install '(srfi 8)'
ocotillo
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b))  ; => 42
```

Ocotillo finds the project through `AKKU_ENV` or the nearest `.akku/lib`
in or above the program's directory, or the working directory for the REPL.
`--library-path DIR` and `R7RS_PATH` add other directories. Libraries need
R7RS source and imports Ocotillo supports; [semantic gaps](docs/compatibility.md) can
still require changes. R6RS libraries and FFI extensions need a port.

The browser REPL installs Akku packages with
`(install-scheme-package '(srfi 8))`. [The REPL](docs/repl.md#akku-packages)
has the details.

## XML and HTML

Ocotillo bundles 24 public XML and HTML libraries. Parse XML with
`(ssax parsing)` or HTML with `(htmlprag)`, query the resulting Scheme
lists with XPath or SXPath, and render them with `(sxml serializer)`.
Use [`(ocotillo xml)`](docs/libraries.md#load-linked-documents-and-dtds)
to allow specific external documents and DTDs.
See the [worked example](docs/libraries.md#process-xml-and-html) and
[library inventory](docs/conformance/wak-sxml-port.md).

## R7RS-large progress

The table tracks library names selected by the published [Red Edition](https://small.r7rs.org/wiki/RedEdition/)
and [Tangerine Edition](https://github.com/johnwcowan/r7rs-work/blob/master/TangerineEdition.md)
ballots and the Yellow features listed in the
[Scheme portability guide](https://docs.scheme.org/guide/r7rs-portable/).
R7RS-large is still under development. See [Standards & Compatibility](docs/compatibility.md)
for implementation limitations.

<!-- BEGIN R7RS-LARGE MATRIX -->

| Edition | Available |
| --- | --- |
| Red libraries | ✓ `(scheme box)`, `(scheme charset)`, `(scheme comparator)`, `(scheme hash-table)`, `(scheme list)`, `(scheme list-queue)`, `(scheme set)`, `(scheme sort)`, `(scheme text)`, `(scheme generator)` (Tangerine/SRFI 158), ordinary `(scheme vector)`, `(scheme lseq)`, `(scheme stream)`, `(scheme ilist)`, `(scheme rlist)`, `(scheme ideque)`, `(scheme ephemeron)` |
| Tangerine libraries | ✓ `(scheme bitwise)`, `(scheme bytevector)`, `(scheme division)`, `(scheme generator)` (SRFI 158), `(scheme fixnum)`, `(scheme regex)`, `(scheme flonum)`, `(scheme mapping)`, `(scheme mapping hash)`, `(scheme show)`. Typed vectors include `(scheme vector base)` and `(scheme vector TAG)` for `s8`, `u8`, `s16`, `u16`, `s32`, `u32`, `s64`, `u64`, `f32`, `f64`, `c64` and `c128`. |
| Yellow features | ✓ Procedural macros and `syntax-case` (SRFI 211), `identifier-syntax`, syntax parameters (SRFI 139), base and generalized `cond` (SRFI 61), `receive` (SRFI 8), `rec` (SRFI 31), `cut`/`cute` (SRFI 26), higher-order `define` (SRFI 219), multiple-value operations (SRFI 195 and 210), splicing binding forms (SRFI 188), identifier aliases (SRFI 212), and identifier properties (SRFI 213) |

<!-- END R7RS-LARGE MATRIX -->

Tangerine replaces the Red generator specification with SRFI 158; it does
not add another library name. The original `(srfi 121)` interface is also available. Its string-library ballot did not reach a
final result. SRFI 152 is available as `(srfi 152)`, not as an adopted
`(scheme string)` facade. SRFI 159, the Tangerine formatting selection,
was withdrawn in favor of SRFI 166; `(scheme show)` re-exports SRFI 159, and SRFI 166 is available separately.

The box, list-queue and division facades re-export `(srfi 111)`, `(srfi 117)` and `(srfi 141)` respectively, sharing their bindings. SRFI 195 extends the same box type to multiple values; SRFI 210 provides multiple-value syntax and procedures. See [SRFI 195](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi195/) and [SRFI 210](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi210/) for examples.

Random-access lists (SRFI 101) support bounded pair operations, logarithmic
binary concatenation, index-sensitive access and updates, and cyclic quotation.
SRFI 101 is advertised; the published variadic append bound omits the
number of arguments. See [complexity notes](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi101/).

SRFI 124 ephemerons use conditional key-owned storage for native pairs,
records, mutable strings and ephemerons; other key types use the permitted
nonbreaking fallback. See [Standards & Compatibility](docs/compatibility.md).

For ordinary Scheme vectors, `(scheme vector)` is distinct from the thirteen
specialized numeric-vector libraries. `(scheme hash-table)` (SRFI 125) and
`(scheme set)` (SRFI 113) provide comparator-based hash tables, sets and
multiplicity-counted bags. See [Standards & Compatibility](docs/compatibility.md) for their supported
operations and limitations.

## Compared with Calysto Scheme

[Calysto Scheme](https://github.com/Calysto/calysto_scheme) also runs Scheme
on Python and uses Python's libraries. Calysto is an interpreter written for
Python, and Ocotillo compiles each program to Python.

| Design | Calysto Scheme | Ocotillo |
| --- | --- | --- |
| Foundation | Continuation-based evaluator | Python code generation |
| Language | Extended Scheme dialect | Portable, standards-oriented Scheme |
| Packages | Python | Python and Scheme |
| Execution | Register machine with a JIT | Ahead-of-time compilation and a runtime library |

| Feature | Calysto Scheme | Ocotillo |
| --- | --- | --- |
| R7RS as a design goal | Not stated | Yes |
| Hygienic macros | No | Yes |
| Standard `syntax-rules` | No, a pattern language of its own | Yes |
| R7RS libraries | No | All R7RS-small declarations |
| Akku packages | No | Yes |
| SRFIs | None documented | 84 bundled SRFI families (130 import names), with partial support; others from Akku |
| Compiled user modules | In memory, by its JIT | Yes, as Python modules |
| Python interoperability | Yes | Yes, and Python imports Scheme libraries |
| Proper tail calls | Yes | [Tail calls across Scheme procedures](docs/compatibility.md#known-limitations), including `apply`, `call/cc`, `call-with-values` and `eval` |
| First-class continuations | Yes, re-entrant | Multi-shot within supported Scheme code |
| Backtracking with `choose` and `fail` | Yes | No |
| Jupyter kernel | Yes | No |
| REPL in the browser | Through a hosted Jupyter server | Yes |

The Calysto column describes version 2.1.9, from its documentation and from
running it. Calysto integrates with Jupyter notebooks. Ocotillo is the one for R7RS programs and libraries, and for
Scheme that Python imports as modules.

The [benchmarks](docs/benchmarks.md) compare 17 workloads on an Apple M3 Pro
running CPython 3.12.14. Relative to hand-written Python, the geometric mean
runtime was **3.3× for Ocotillo**, 90× for Calysto with its JIT and 785×
without it. Calysto with its JIT was faster than Ocotillo on `tak` and
`strings`. Startup is measured separately.

## More

- [Scheme and Python](docs/python.md): imports, the dot syntax, names, and embedding
- [The command and the REPL](docs/repl.md): running programs, projects and the library cache, and the native and browser REPLs
- [Using libraries](docs/libraries.md): imports, local libraries and packages
- [API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/): exports, implementation notes and examples
- [Fetch, Futures & Executors](docs/fetch-futures.md), including [isolated workers](docs/fetch-futures.md#workers)
- [Standards & Compatibility](docs/compatibility.md): what is implemented and where it differs, including the boundaries of multi-shot `call/cc`
- [Internals](docs/internals.md): the compiler pipeline, the Python it emits, and the repository layout
- [Profiling](docs/benchmarks.md#profiling-a-program) for Scheme, compiler and memory hotspots
- [Benchmarks](docs/benchmarks.md): timings against hand-written Python and Calysto Scheme
- [Development](docs/development.md): tests, releases, and building the browser REPL
- [Changelog](CHANGELOG.md)

## License

Ocotillo's original code is released under the [MIT License](LICENSE).
Third-party material retains its existing licenses:

- John Cowan's MIT-licensed SRFI 128 implementation retains its source notices.
- The pinned SRFI [64](tests/srfi64/), [113](tests/srfi113/),
  [116](tests/srfi116/), [125](tests/srfi125/), [127](tests/srfi127/) and [222](tests/srfi222/)
  conformance fixtures retain their MIT license notices.
- The adapted SRFI 41, 116 and 127 implementations retain their upstream
  notices in the bundled sources, including the [SRFI 116 license](ocotillo/srfi/116.LICENSE).
- The Chibi-derived SRFI [41](tests/srfi41/) and [101](tests/srfi101/)
  test fixtures retain their accompanying notices.
- The adapted SRFI [188](tests/test_srfi188.scm), [212](tests/test_srfi212.scm)
  and [213](tests/test_srfi213.scm) test suites retain their upstream MIT notices.
- The bundled Chibi test suite and Scribble sources retain their BSD license
  notices in [tests/chibi/COPYING](tests/chibi/COPYING) and
  [ocotillo/chibi/COPYING](ocotillo/chibi/COPYING).
- The pinned R7RS report retains its own attribution and adaptation permission,
  described in [docgen/sources/README.md](docgen/sources/README.md).
- The XML sources retain their component notices for
  [SSAX](ocotillo/xml/ssax/LICENSE), [SXML Tools](ocotillo/xml/sxml-tools/LICENSE)
  and [WAK Common](ocotillo/xml/private/LICENSE). HTMLPrag includes its
  [attribution](ocotillo/xml/htmlprag/COPYING), [LGPL](ocotillo/xml/htmlprag/LICENSE-LGPL)
  and [X11](ocotillo/xml/htmlprag/LICENSE-X11) licenses.

Previously released versions retain their original license terms.

Adapted SRFI reference sources and tests retain their notices and pinned
upstream links in the corresponding numbered `.LICENSE` files under
[ocotillo/srfi](ocotillo/srfi/).
