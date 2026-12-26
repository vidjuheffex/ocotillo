# Using libraries

Ocotillo uses ordinary Scheme library names. Libraries bundled with Ocotillo,
local Scheme source, Akku packages and installed Python packages can all be
imported by name.

## Import a library

```scheme
(import (scheme base)
        (scheme write)
        (srfi 1))

(display (iota 5)) ; (0 1 2 3 4)
```

Use `(scheme ...)` for standard libraries, `(srfi ...)` for individual
SRFIs and Python module names for Python libraries. The
[API reference](https://vidjuheffex.github.io/ocotillo/docs/reference/) lists all bundled public libraries and their exports.
[Standards & Compatibility](compatibility.md) describes standards coverage
and limitations.

Import sets let you select, exclude, rename or prefix bindings:

```scheme
(import (only (srfi 1) iota))
(import (except (scheme base) cond) (srfi 61))
(import (rename (srfi 219) (define define219)))
(import (prefix (scheme write) io-))
```

The second example replaces base `cond` with the generalized SRFI 61
version; the third imports SRFI 219's higher-order definitions under a
different name. Import sets work for procedures and macros. See
[Python interoperability](python.md) for Python imports.

For procedural macros and syntax extensions, see [SRFI 211](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi211/),
[splicing bindings (SRFI 188)](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi188/),
[identifier aliases (SRFI 212)](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi212/) and
[identifier properties (SRFI 213)](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi213/).

## Process XML and HTML

SSAX parses XML from a port. HTMLPrag accepts HTML from a string or port,
including fragments with missing end tags. Both produce SXML lists. A
document starts with `*TOP*`, attributes live under `@`, and auxiliary
data such as ID indexes lives under `@@`.

```scheme
(import (scheme base) (scheme write)
        (ssax parsing) (sxml ddo-txpath) (sxml modif) (sxml serializer))

(define doc
  (ssax:xml->sxml
    (open-input-string "<page><title id='intro'>A &amp; B</title></page>")
    '()))
(define heading (sxml:modify '("/page/title" rename h1)))
(define select (ddo:txpath "//h1[@id=$key]"))
(define nodes (select (heading doc) '((key . "intro"))))
(display (srl:sxml->html-noindent (car nodes)))
; <h1 id="intro">A &amp; B</h1>
```

Compile a selector once and apply it to multiple trees. For example,
`(select (html->sxml "<h1 id='intro'>Hello</h1>") '((key . "intro")))`
uses the same selector after importing `(htmlprag)`. Use `ddo:xpath-expr`
for a union or a scalar expression such as `count(//h1)`. Distinct document
order keeps two identical siblings separate and returns a node reached
by both branches of a union once.

`sxml:modify` shares untouched subtrees with its input. Use `sxml:modify!`
only on a tree you own. After a structural edit, rebuild any indexes or
parent pointers that refer to the original nodes.

For input containing delayed subtrees, import `(scheme lazy)` and
`(sxml lazy-xpath)`. A promise may produce one node or a list of siblings.

```scheme
(define tree (list '*TOP* (list 'r '(i "A") (delay '((i "B") (i "C"))))))
(define results ((lazy:txpath "/r/i") tree))
(lazy:car results)                         ; (i "A")
(lazy:result->list (lazy:cdr results))     ; ((i "B") (i "C"))
```

Use `lazy:null?` to test for an empty result. Counting or materializing
all matches forces deferred portions. SSAX's `ssax:xml->sxml` builds an
ordinary tree. For a structural summary directly from an input port,
use `xml-guide-flat` from `(sxml guides)`.

See the [XML library inventory](conformance/wak-sxml-port.md) for
query, transformation, serialization and parser entry points.

## Find and install libraries

| Source | How to use it |
| --- | --- |
| Bundled Scheme libraries | Import directly; no additional installation. |
| Local Scheme libraries | Set `library-path` in `pyproject.toml` or pass `--library-path DIR`. |
| Akku packages | Install with Akku; see the [Akku guide](repl.md#akku-packages). |
| Python distributions | Install into the Python environment that runs Ocotillo. |
| Browser packages | Use the [browser REPL's package installers](repl.md#scheme-packages). |

See [library search order](repl.md#where-libraries-are-found) for directory
precedence and project discovery.

## Create your own library

A Scheme library declares its public bindings explicitly. For example, save
this as `src/example/greeting.sld`:

```scheme
(define-library (example greeting)
  (export greet)
  (import (scheme base))
  (begin
    (define (greet name)
      (string-append "Hello, " name "!"))))
```

Configure the source directory:

```toml
[tool.ocotillo]
library-path = ["src"]
```

Then import `(example greeting)` from a program or the REPL.
See [Creating and distributing Scheme libraries](packaging.md) for the complete
project example, Python wheels and publishing.

## Includes and feature detection

`include` and `include-ci` splice source from files relative to the containing
source file; the latter folds identifier case. `include-library-declarations`
includes library declarations. Use `import` for independent libraries instead.

Use `cond-expand` to select code based on features or library availability:

```scheme
(import (scheme base))
(cond-expand
  ((library (srfi 8)) (import (srfi 8)))
  (else))
```

The `features` procedure lists available feature identifiers. Library
availability and feature support are not interchangeable. Browser-compiled
REPL code can test `emscripten` or `wasm32`; bundled libraries compiled ahead
of time have already selected their compile-time branches.

## Dynamic evaluation

For runtime source loading and evaluation, see
[(scheme load)](https://vidjuheffex.github.io/ocotillo/docs/reference/scheme_load/),
[(scheme eval)](https://vidjuheffex.github.io/ocotillo/docs/reference/scheme_eval/) and
[(scheme r5rs)](https://vidjuheffex.github.io/ocotillo/docs/reference/scheme_r5rs/).
