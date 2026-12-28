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

## Generate an API reference

Put `;;>` comments directly above the library declaration and each definition.
Indentation before the marker is optional. A blank source line ends a comment
block. Use an empty `;;>` line to start a new paragraph.

```scheme
;;> Arithmetic helpers.
(define-library (example math)
  (export square fourth-power)
  (import (scheme base))
  (begin
    ;;> Multiply \var{x} by itself.
    (define (square x) (* x x))

    ;;> Apply \ref{square} twice.
    ;;> \example[(fourth-power 3)]
    (define (fourth-power x) (square (square x)))))
```

Save this as `src/example/math.sld`. Run the following command offline after
installing Ocotillo.

```sh
ocotillo docs --source src --output docs/reference
```

This writes `docs/reference/index.md`. Add that path relative to your MkDocs
docs directory to `nav` and enable `fenced_code` and `attr_list`. Keep the
generated page separate from handwritten guides. For a specific URL, use
`--output docs/api-reference.md`. Existing destination files are replaced.
Repeat `--source` to combine several files or directories on one page. Use
`--format html` for an HTML article or `--format xml` for XML.

The command reads `.sld` files and follows local includes. It lists exports
from the active `cond-expand` branches, including renamed bindings. Put a
`;;>` comment before a `define-values` form to document all its names, or
above a record field to describe its accessor and modifier. A reference such as
`\ref{square}` links within the library. Use `\ref["(example math)"]{square}`
to name another library in the build. Unknown targets and unsupported
commands fail the build. See [supported markup](development.md#generating-the-documentation)
and [extraction limits](compatibility.md#documentation).

### Work with the SXML

`(chibi scribble)` exports the original `scribble-parse` and `scribble-read`
port procedures. For rendering, pass a markup string to `(ocotillo scribble)`.
The result is ordinary SXML, ready for queries and transformations.

```scheme
(import (scheme base) (scheme write)
        (ocotillo scribble) (sxml modif))

(define fragment (scribble->sxml "Use \\bold{care}."))
(define emphasize (sxml:modify '("//strong" rename em)))
(display (documentation->html (emphasize fragment)))
; Use <em>care</em>.
```

For complete library source strings, pass a list of `documentation-source`
results to `documentation-reference`. Render the resulting `*TOP*` tree with
`documentation->html`, `documentation->xml` or `documentation->markdown`.
The CLI handles file discovery, includes and compiler analysis. The Scheme
procedure reads direct declarations, reports include directives as data and
leaves macros and conditional branches unexpanded.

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

### Load linked documents and DTDs

A loader decides which documents and external DTDs the parser may read.
This example allows one HTTPS document and maps its relative `ids.dtd`
reference to a trusted local file. Replace the two URIs and path with
your own resources.

```scheme
(import (scheme base) (ocotillo xml) (sxml xpath-context--xlink))

(define entry "https://example.org/books/catalog.xml")
(define (load-book-resource purpose uri)
  (cond ((and (eq? purpose 'document) (equal? uri entry))
         (fetch-xml-resource uri))
        ((and (eq? purpose 'dtd) (equal? uri "https://example.org/books/ids.dtd"))
         (read-xml-resource "schema/ids.dtd"))
        (else #f)))

(parameterize ((current-xml-resource-loader load-book-resource))
  (xlink:get-document-by-uri entry))
```

Use `xlink:get-document-by-uri` for ID indexing and link metadata, or
`sxml:document` for a plain XML or HTML tree. To follow links one level,
call `((xlink:get-documents-with-params '(docs 1)) entry)` in the same
scope and allow the target URIs in the loader. For an existing input
port, set `current-xml-base-uri` to the document URI around the call to
`xlink:parser`. SRFI 275 resolves relative references against that base.

The loader receives `'document` or `'dtd` and a URI string. Return `#f` to
decline, or a pair such as `(cons 'xml text)` or `(cons 'html text)`.
An unavailable DTD contributes no ID declarations. An unavailable
document yields `#f` and an XLink diagnostic. With no loader installed,
explicit document loads raise an error.

Both helpers read UTF-8, including an optional byte order mark. The HTTP
helper uses the response media type and falls back to the filename.
It returns `#f` for unsuccessful HTTP statuses. Fetch errors propagate.
The default response limit is 8 MiB per request. Set
`fetch-max-response-bytes` from `(ocotillo fetch)` to change it.
Desktop requests reject redirects. [Browser restrictions](compatibility.md#xml-and-html)
apply. Choose trusted local paths explicitly and check the purpose and URI
before calling either helper.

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

## Bindings and pipelines

Import SRFI 5 with a prefix to keep the standard `let` in scope. SRFI 197
passes each result to the placeholder in the next step. SRFI 156 turns
comparisons containing placeholders into predicates.

```scheme
(import (scheme base) (srfi 1) (prefix (srfi 5) extended:)
        (srfi 156) (srfi 197))
(extended:let ((low 0) xs -1 2 4)
  (chain xs (filter (is low < _) _) (apply + _))) ; => 6
```

For optional defaults use SRFI 227, for currying use SRFI 232, and for
procedure combinators use SRFI 235. SRFI 239 destructures pairs, empty lists
and dotted tails. SRFI 145 checks assumptions and evaluates diagnostics
only on failure.

## Data processing

Use SRFI 171 to filter and reduce without allocating an intermediate list.

```scheme
(import (scheme base) (srfi 171))
(list-transduce (tfilter odd?) + 0 '(1 2 3 4)) ; => 4
```

SRFI 189 represents optional results and alternatives. SRFI 196 supplies
ranges and SRFI 214 supplies growable vectors. Use SRFI 217 for sets of
fixnums and SRFI 224 for mappings keyed by fixnums. SRFI 225 provides
dictionary operations across collection types. Prefix SRFI 250 when using
its insertion-ordered tables alongside another hash table library.

## Dynamic parameters

SRFI 39 shares `make-parameter` and `parameterize` with `(scheme base)`.
Calling a parameter with a value updates its nearest dynamic binding.
Outside `parameterize` this changes the global default.

```scheme
(import (scheme base) (srfi 39))
(define width (make-parameter 80))
(parameterize ((width 40))
  (width 60)
  (width)) ; => 60
(width)    ; => 80
```

A converter runs on initialization, rebinding and assignment. A new SRFI 18
thread copies the current dynamic values when it is created. A coroutine
generator uses its caller's bindings on each turn unless it binds its own.

## Command-line tools

Use SRFI 193 to locate data beside the running script even after changing
directories. Use SRFI 37 to fold options and operands over an initial state.

```scheme
(import (scheme base) (srfi 37) (srfi 193))
(define verbose
  (option '(#\v "verbose") #f #f
          (lambda (opt name arg count) (+ count 1))))
(args-fold (command-args) (list verbose)
           (lambda (opt name arg count) (error "unknown option" name))
           (lambda (operand count) count)
           0)
```

For portable diagnostics, SRFI 112 reports the host and interpreter.
SRFI 19 formats dates, SRFI 175 handles ASCII and SRFI 233 reads and writes
INI files. SRFI 194 builds generators backed by SRFI 27 random sources.
Use SRFI 234 to order dependencies and SRFI 272 to pretty-print data.
Import a single pretty printer level or use prefixes for overlapping names.

```scheme
(import (scheme base) (srfi 19) (srfi 272 advanced))
(parameterize ((pp-width 50))
  (pp (list 'generated (date->string (current-date 0) "~4"))))
```
