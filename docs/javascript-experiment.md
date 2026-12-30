# JavaScript compilation target

Python hosts the compiler. JavaScript is an ahead-of-time deployment target
for the Scheme code and libraries that a program uses. Ocotillo resolves
imports and expands macros at build time, then emits a standalone ES module
with its required runtime helpers. It runs in a browser or Node without
Python, Pyodide or a Scheme interpreter.

The goal is consistent Scheme behavior for supported programs. The standalone
target has no runtime compiler, `eval`, dynamic `load`, REPL or virtual file
system. The browser REPL uses the separate Python implementation on Pyodide.
Use `(ocotillo javascript)` for explicit host interoperation. Coverage is
experimental and does not extend to every R7RS library.

## Build a module

Save this as `app.scm`:

```scheme
(import (scheme base))
(define (square n) (* n n))
(square 6)
```

```sh
ocotillo build --target javascript app.scm -o app.mjs --export square
node --input-type=module -e 'import result, {square} from "./app.mjs"; console.log(result, square(7n))'
```

The module's default export is the final expression (`36n` in this example).
A definitions-only program has an undefined default export. Repeat
`--export NAME` to expose a top-level definition under its original Scheme
name. For names such as `count-down`, use the quoted ES module export spelling
`import {"count-down" as countDown} from "./app.mjs"`.

Named exports are snapshots taken after the program initializes, not live
aliases to Scheme bindings. Exported procedures drive tail calls and CPS
internally; JavaScript callers use the target's Scheme value representations,
including BigInt for exact integers. Procedures returned directly from an
exported procedure are wrapped too. Automatic conversion of host values,
callbacks, procedures embedded in collections and multiple values when
calling module exports from JavaScript is not provided. Unpack multiple values inside Scheme.

The same module can be imported from a browser's module script and served
as JavaScript over HTTP. There is no external Scheme runtime file to deploy.
Native JavaScript imports remain ordinary ES module dependencies. The build accepts one program entry, `--library-path` and a `.mjs` (or `.js`)
output file. `--build-dir` is Python-only. Use `.mjs` for Node without a
package configuration declaring ES modules. The default build target remains
Python.

## Python API

```python
from ocotillo import compile_javascript, build_javascript

source = "(define (square x) (* x x)) (square 6)"
js = compile_javascript(source, exports=["square"])
build_javascript("app.scm", "app.mjs", exports=["square"])
```

Both APIs accept `library_path`; `compile_javascript` also accepts
`filename` and a mapping of library names to source strings. Compilation
errors in the supported compiler diagnostic paths raise
`JavaScriptCompileError` with the source and target context. A failed
compilation does not write the output file. Initializers execute when the
module loads, not during compilation. Compile only trusted Scheme source.

The original private expression emitter remains available for compiler
experiments and regression tests:

```python
from subprocess import run
from ocotillo.lang.javascript import compile_expression

libraries = {
    ("app", "names"): """
        (define-library (app names)
          (export greeting)
          (import (scheme base) (scheme char))
          (begin
            (define (greeting name)
              (string-append "Hello " (string-upcase name)))))"""
}
js = compile_expression("""
    (import (scheme base) (app names))
    (greeting (vector-ref (list->vector (list "Marfa")) 0))
""", libraries=libraries)
run(["node", "-e", f"console.log(String({js}))"], check=True)
```

The output prints Hello MARFA. Browser code can use the same expression.
Compilation uses Python for reading, expansion and resolving standard imports.
The emitted expression contains only the referenced JS runtime fragments.

## Library discovery and macros

Pass the program path as `filename` to discover libraries relative to the
program. Pass additional search roots in `library_path`. For example, save
the library above as `src/app/names.sld` and replace the keyword argument
`libraries=libraries` with `library_path=["src"]`. Explicit source strings
take precedence. The source resolver reads Scheme files without installing
their Python modules. A library initializes once per evaluation.

Use local definitions or imported user-library values for exports. Top-level
and exported `syntax-rules` expand during compilation. The compiler retains
private helpers referenced by exported macros. Import sets support `only`,
`except`, `prefix` and `rename`. Cycles and procedural transformers are
unsupported. Avoid conflicting imports.

A Scheme library can use `set!` on its own private and exported variables.
All Scheme imports and re-exports see the same variable, including renamed
and prefixed imports. An importer cannot assign directly to an imported
variable. To let callers change state, export a procedure or an assignment
macro that updates the variable in its defining library. Each independently
instantiated JavaScript module has its own library state.

The standalone target also supports `(srfi 211 identifier-syntax)`.
The shared Scheme expander resolves reads, calls in operator position
and assignments before JavaScript generation. For example, both targets
return 42 for this program.

```scheme
(import (scheme base) (srfi 211 identifier-syntax))
(define slot (vector 20))
(define-syntax count
  (identifier-syntax
    (_ (vector-ref slot 0))
    ((set! _ value) (vector-set! slot 0 value))))
(set! count (+ count 22))
count
```

A single-template binding such as `(identifier-syntax (vector-ref slot 0))`
rejects assignment. The two-clause form can also expand to a direct
`set!` on a private library variable. A caller's local variable with the
same name remains untouched.

## Conditional compilation

Both expression-level and library-declaration `cond-expand` use the
execution target rather than the Python process that performs compilation.
The same source can select the appropriate interoperation library:

```scheme
(import (scheme base))
(cond-expand
  (javascript (import (ocotillo javascript)))
  (python (import (ocotillo python))))
```

The `javascript` feature identifies the standalone ES module target;
`python` identifies the Python runtime, including the Pyodide REPL.
Both targets advertise `ocotillo` and the current version identifier.
The standalone target also advertises `ieee-float`, `ratios`, `exact-complex`
and `srfi-180`. It does not advertise `r7rs` or infer host OS, CPU, endianness,
Node or browser features at build time. `(features)` reports the same
feature identifiers that `cond-expand` recognizes for that target.

A JavaScript `(library ...)` requirement recognizes the target's supported
standard-library subset and virtual libraries, including
`(ocotillo javascript)`, `(ocotillo futures)`, `(srfi 290)`,
`(ocotillo fetch)`, `(srfi 291)`, `(srfi 180)` and
`(srfi 211 identifier-syntax)`. The last import does not imply support for
the full `(srfi 211)` library or the `srfi-211` feature.
Unsupported bundled libraries and Python modules do not count as available.
User Scheme sources are discovered through the same explicit source map
and library paths as imports, without compiling or executing them. A
positive probe means that a library is discoverable, not that every
export or transitive dependency is supported. Native ES module specifiers
are resolved by the eventual host; their availability is not inferred at
compile time, even for `(ocotillo javascript |node:path|)`.

The Python target retains its existing feature and library discovery
behavior. No conditional compilation runtime is emitted unless the
program explicitly uses `features`.

## JavaScript interoperability

The target-only `(ocotillo javascript)` library is an explicit boundary to
the host. It shares the object operations and dot syntax of
[`(ocotillo python)`](python.md), and uses ordinary Scheme procedures as
callbacks. It does not change ordinary Scheme truthiness or
numeric operations. Callable native values support ordinary Scheme procedure
application with automatic boundary conversion. Its bindings support the standard
import modifiers and re-exports.

### Native ES modules and globals

```scheme
(import (scheme base)
        (ocotillo javascript)
        (rename (ocotillo javascript |node:path|) (namespace path)))

(call-method path "basename" "/tmp/example.scm")
```

The three-part library name `(ocotillo javascript |module-specifier|)`
exposes the native module namespace as `namespace`. The vertical bars are
standard Scheme identifier escaping. The compiler generates a static ES
namespace import once per specifier, including imports from linked Scheme
libraries. The host's module loader resolves the specifier, relative to
the **generated JavaScript file**, and evaluates the imported module once.
Python does not execute or resolve the host module at compile time.
The private expression emitter cannot perform native imports; use
`compile_javascript` or `ocotillo build --target javascript`.

`js-global` obtains a named property of `globalThis`, raising an error
for missing globals. Browser and Node globals are host-specific.

### Automatic scalar conversion

Foreign operations convert arguments, results and callback values at the
boundary. Inside ordinary Scheme expressions, the same Scheme semantics apply.

| Scheme value | JavaScript representation |
| --- | --- |
| Boolean | Boolean |
| String or character | String snapshot |
| Safe exact integer | Number |
| Inexact real | Number |
| Scheme procedure | Native callback (identity cached) |
| Opaque host value | Original native value |

A native Boolean, String, Number or BigInt returns as a Scheme boolean,
string, inexact real or exact integer respectively. A native false value is
Scheme `#f`. An integral Number remains inexact; use Scheme's numerical
conversion when an exact result is required. To pass a BigInt explicitly,
use `scheme->js`; an exact integer outside the safe Number range raises a
boundary error instead of silently losing precision.

Native objects, arrays, functions, symbols, null and undefined stay opaque.
Null and undefined are distinct from the Scheme empty list and from each
other. Scheme lists, vectors, rationals, complex numbers and arbitrary
Scheme objects do not automatically become host objects; use a deliberate
conversion. Conversions of containers are shallow. Separate standalone
modules cannot exchange opaque wrappers without an explicit host interface.

| Procedure | Semantics |
| --- | --- |
| `(js-value? x)` | Whether x is an opaque host value |
| `(scheme->js x)` | Explicit opaque scalar; exact integers become BigInt |
| `(scheme->js-number x)` | Explicit opaque Number; rejects unsafe exact integers |
| `(js->scheme x)` | Unwrap an explicit scalar, or return an already-converted scalar |
| `(js-null)`, `(js-undefined)` | Distinct opaque values |
| `(js-null? x)`, `(js-undefined? x)` | Test those values |
| `(js-eq? a b)` | Object.is after host conversion |
| `(vector->js-array xs)` | Shallow native array, converting each element |
| `(js-array->vector xs)` | Shallow Scheme vector, converting native scalar elements |

### Shared object operations and dot syntax

| Procedure | Semantics |
| --- | --- |
| `(attribute-ref object name)` | Read property |
| `(attribute-ref/default object name fallback)` | Read property or return fallback if absent |
| `(attribute-set! object name value)` | Write property, return native undefined |
| `(attribute-exists? object name)` | Test property existence (including inherited properties) |
| `(attribute-delete! object name)` | Delete property or report failure |
| `(method-ref object name)` | Obtain an opaque bound native function |
| `(call-method object name arg ...)` | Call method with original receiver as this |
| `(make-object constructor arg ...)` | Construct native object |
| `(item-ref object key)` | Read property by string, numeric or native symbol key |
| `(item-set! object key value)` | Write property by key |
| `(item-delete! object key)` | Delete property by key |
| `(js-callback procedure)` | Explicitly obtain an opaque native callback (normally unnecessary) |

Attribute and method names are Scheme strings.

The same compiler binding `dot-syntax` is exported by both host libraries.
It is local to the importing module, including hygienic macro templates.
Without it, dotted identifiers are ordinary Scheme identifiers.

```scheme
(import (scheme base) (ocotillo javascript))

(define document (js-global "document"))
(define button (.createElement document "button"))
(set! button.textContent "Click me")
(.appendChild document.body button)
(button.setAttribute "title" "Example")
(node:path..basename "/tmp/example.scm") ; Node only
```

A dotted method call preserves the receiver. `module..name` emits a static
ES module import using the module's spelling; for arbitrary specifiers,
including relative file paths, use the explicit namespace import form above.
Callable native values retain their opaque identity but can be applied
directly, passed to `apply` and `map`, and satisfy `procedure?`. Plain
application uses an undefined native receiver; use a dotted call or
`method-ref` when a method needs its receiver.

```scheme
(define sqrt (attribute-ref (js-global "Math") "sqrt"))
(sqrt 49)
```

Import `(except (ocotillo javascript) dot-syntax)` to use only the procedures.

Host operation failures include their operation and original message;
in CPS mode they are delivered to Scheme exception handlers as errors.
Loader failures are native ES module loader errors.

### Browser callbacks

```scheme
(import (scheme base) (ocotillo javascript))

(define document (js-global "document"))
(define button (.createElement document "button"))
(set! button.textContent "Click me")

(define (clicked event)
  (set! button.textContent "Clicked"))

(.addEventListener button "click" clicked)
(.appendChild document.body button)
;; (.removeEventListener button "click" clicked)
```

Callback arguments and results follow the same scalar conversion policy;
Scheme procedures returning an unspecified result return native undefined.
The same Scheme procedure maps to the same native callback, so APIs such
as removeEventListener can reuse it. The native callback receiver is not
supplied as an argument. Both direct and CPS callbacks use the corresponding
trampoline. A CPS callback is a new JavaScript invocation with its own dynamic
control scope, so it cannot restore an earlier callback's or caller's
continuation, parameter bindings, or exception handlers. A continuation
captured and invoked inside one callback retains ordinary supported Scheme
behavior. Dynamic module loading remains unsupported. A callback that suspends
returns a native Promise; a synchronous callback still returns immediately.

The FFI is emitted only when used. Foreign operations that return Numbers
select the wider numeric runtime. The virtual target-only libraries are
not installed as Python libraries, and are not yet discoverable by the
Python language server. JavaScript-target `cond-expand` probes recognize
the virtual interop library itself.

## Futures and native Promises

The JavaScript target implements the same `(srfi 290)` and
`(ocotillo futures)` interfaces as the desktop, on the native JavaScript
event loop. Use ordinary Scheme `async`, `await`, `touch`, `await-all`,
eager and lazy futures, polling and readiness notification.

```scheme
(import (scheme base) (ocotillo futures) (ocotillo fetch))

(define (fetch-text url)
  (response-text (fetch url)))

(define job (async (fetch-text "https://example.com/data")))
(await job)
```

Fetch suspends internally; applications do not need explicit Promise
adapters for HTTP. For other native APIs, `promise->future` converts an
opaque native Promise or thenable to an eager
Scheme future. Fulfillment uses the normal FFI scalar conversion; rejection
raises the converted original reason when touched. For example a rejected
native Error remains an opaque JavaScript object whose `message` can be read
with `attribute-ref` or dot syntax.

`future->promise` starts a Scheme future if necessary and returns an opaque
native Promise for passing to a host API. It applies the normal FFI
conversion to a single successful value, or rejects with the Scheme raised
value (unwrapping an opaque native reason). Zero and multiple values
require an explicit Scheme representation before crossing this boundary.
There is no implicit Promise assimilation in Scheme or implicit waiting
when returning a future.

The future operations use the JavaScript event loop, not web workers:
`spawn` and `make-eager-future` schedule cooperative tasks, not CPU-parallel
work. A long synchronous Scheme computation can still block the event loop.
Lazy futures capture parameter bindings at creation, and start at first
demand. Completed values, including multiple values and failures, are
retained. `future-on-ready!` schedules a one-shot observer without starting
a lazy future and returns a withdrawal procedure. `touch` and `await`
accept the same optional timeout thunk and nonnegative numeric seconds as
desktop futures; absolute SRFI 18 time objects and durations beyond the
host timer's range are unsupported. Timeout does not cancel the underlying
future or Promise.

A suspension retains the current logical invocation, parameter cells,
exception handlers and dynamic-wind extent. It does not run entry or exit
hooks merely because the event loop runs another task. A continuation
captured within a task can be reused after an await in that task; jumping
to a continuation owned by another task or host invocation remains an
explicit boundary error. New tasks inherit parameter bindings, not the
caller's exception handlers or continuations.

When a future operation is referenced, the linked program selects the
suspensible CPS driver. Native ES module initialization uses top-level
await to complete suspended library and program initializers in order.
An exported procedure or native callback returns a native Promise **only
if it suspends**. JavaScript callers can use `await` on either result.
Named exports still use the Scheme value representation rather than
automatically marshalling host arguments. The synchronous CPS driver and
direct arithmetic-only modules remain unchanged; unused future imports
add no runtime. Ordinary Scheme futures do not require the FFI.

The standalone target does not yet implement desktop scheduler adapters,
executors or SRFI 18 threads. The browser REPL's Pyodide/JSPI implementation
is a separate target.

## Portable Fetch

The standalone target supports `(srfi 291)` and `(ocotillo fetch)` with
identical bindings, using native Fetch in Node and browsers. HTTP requests
and body consumers suspend Scheme internally on the event loop; HTTP
failure statuses are ordinary responses, while transport failures and
abort signals raise Scheme Fetch errors. No FFI or future imports are
required. A referenced Fetch binding selects the suspensible CPS driver;
unused imports add no runtime.

See [Fetch, Futures & Executors](fetch-futures.md#standalone-javascript-target)
for the native transport profile and its explicit differences from Python.

## Control and numbers

Direct calls use the JS stack for non-tail recursion. Tail calls return a
pending call to an iterative driver. A resolved control operation such as
`call/cc`, `values`, `parameterize` or `guard` switches the linked program
and its libraries to the [shared CPS graph](../benchmarks/shared_cps/README.md).
Ordinary arithmetic needs no continuation runtime. Neither path loads
Python or Pyodide in the browser.

For example, this program returns 42. The same saved continuation is
invoked twice, each time returning two values to the original consumer.

```scheme
(let ((saved #f))
  (let-values (((a b) (call/cc (lambda (k) (set! saved k) (values 0 40)))))
    (if (< a 2) (saved (+ a 1) b) (+ a b))))
```

Both direct and CPS code bind the `case` key once and pass that same value
to a selected `=>` recipient. Simple labels use `Object.is`, preserving
numeric exactness and the sign of zero. Rational and complex labels also
use the numeric helper. This does not add general equality procedures.

The shared pass allocates lexical locations for `letrec` and internal
definitions before evaluating their initializers. It handles fixed and
dotted `define-values` bindings, `define-record-type` and first-match
dispatch from `(scheme case-lambda)`. Import `(scheme lazy)` for `delay`,
`delay-force`, `force`, `make-promise` and `promise?`. Forcing uses a
trampoline and rechecks the shared promise after a thunk returns, so
re-entry cannot overwrite an already memoized result.

The generated runtime handles zero or multiple values, `dynamic-wind`,
parameters, Scheme handlers and `guard`. The program can capture inside
a call to an exported procedure. Invoking a continuation saved by a
previous library or module initializer, or a previous JavaScript invocation raises an
explicit JS error. Each initializer and each host call to an exported
procedure has its own driver. Scheme procedures check fixed and rest arity, including
the consumer of `call-with-values`. During CPS execution an argument count,
type or range error reported by the runtime goes through Scheme handlers.
For example, `(guard (e (else 99)) (car '()))` returns 99 on both targets.
Other JS exceptions can still escape to the host. Unpack multiple values
inside Scheme before returning a result to JavaScript.

Exact integers use BigInt. The arithmetic helpers also support reduced exact
fractions, JS floating-point numbers and rectangular complex numbers.
Binary arithmetic on unboxed numbers can omit the wider runtime.
Both implementations validate operand types and promote mixed arithmetic.
Mixed comparisons keep the exact operand intact, including above 2^53.
An unrelated fraction in another expression cannot change the answer.
Integer division accepts finite integral numbers and preserves inexactness
except for the exact-zero case. Exact rationals and rectangular numbers
are tagged by the runtime that constructed them.

`=` compares numbers. `eqv?` distinguishes exactness and the signs of
inexact zero. `equal?` also compares strings, pairs and vectors by content
and terminates on cycles. `eq?` uses identity for boxed values.

## Rational approximation

`(rationalize x tolerance)` works on real numbers. For finite inputs it
chooses the simplest rational in the closed interval around `x`. Both
targets use the magnitude of the tolerance and compute the endpoints
exactly, including the precise binary values of inexact operands. The
result is inexact if either operand is inexact.

```scheme
(import (scheme base))
(rationalize (exact .3) 1/10)  ; 1/3
(rationalize .3 1/10)          ; approximately 0.3333333333333333
(rationalize -5/4 1/4)         ; -1
```

Both targets follow the same non-finite conventions. NaN propagates.
An infinite tolerance gives inexact zero for finite input and NaN for
infinite input. An infinite center with finite tolerance keeps its sign.
An inexact result beyond the floating-point range rounds to signed infinity.

## Error classification

Portable handlers can test `read-error?` and `file-error?`. Under
[R7RS §6.11](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-8.html#node_sec_6.11)
the distinction depends on where the condition originated. An ordinary
`error`, reading a closed string port, a Fetch failure or a JavaScript
exception with a similar name does not qualify.

The standalone target has private condition types for these predicates.
It does not currently provide `(scheme read)` or `(scheme file)`, so there
is no Scheme operation on this target that produces a datum-reader or
file-opening condition. Python provides both libraries.

## Number conversions

Both number conversions are available from `(scheme base)`. A counter
can update its label without importing a JavaScript global.

```scheme
(import (scheme base))
(define (label count) (string-append "Count: " (number->string count)))
(label (string->number "2a" 16))  ; "Count: 42"
```

`number->string` produces a fresh Scheme string. Exact integers,
fractions and rectangular numbers support radices 2 through 36, including
the standard 2, 8, 10 and 16. Inexact output requires radix 10.
`string->number` consumes the entire string, including any radix and
exactness prefixes. Malformed numbers return `#f`. Invalid argument
types and radices signal errors. Decimal `#e` input uses integer
arithmetic. To bound allocation the JavaScript reader declines nonzero
exact decimals requiring a power of ten beyond 1,000,000.

`(scheme complex)` and `(scheme inexact)` support rectangular and polar
numbers, transcendental functions and both arities of `atan` and `log`.
Exact nonnegative perfect-square ratios retain exact roots. The sign of an
explicit imaginary zero matters on the branch cuts of `log`, `asin` and
`acos`. Host math functions and binary64 range can affect rounding and
extreme or non-finite complex inputs.

Both targets accept polar input and reject
repeated radix prefixes and exact non-finite input. Both preserve a
negative zero imaginary component paired with a rational real part.

See the [base procedure inventory](javascript-base.md) for coverage and costs.

## In-memory ports

Use `(scheme base)` to read and write Unicode characters or bytes without
a host stream. For example, this program returns `"🌵"` after a UTF-8 round trip.

```scheme
(import (scheme base))
(define out (open-output-bytevector))
(call-with-port out
  (lambda (p) (write-bytevector (string->utf8 "🌵") p)))
(define in (open-input-bytevector (get-output-bytevector out)))
(utf8->string (read-bytevector 4 in))
```

Input ports take a snapshot. Peeking leaves the next character or byte in
place. Text positions count Unicode code points and `read-line` recognizes
LF, CR and CRLF. Output snapshots are independent copies and remain
available after closing. Flushing validates the open output port. All
writes to a memory port are already visible.

Each standalone module starts with empty text input and separate string
buffers for output and errors. Output accumulates until the port is discarded.
Use `parameterize` with `current-input-port`, `current-output-port` or
`current-error-port` to redirect operations, including to binary ports.
A callback passed to `call-with-port` closes the port on normal return and
forwards all its values. An escape or exception bypasses that close. A
resumed callback that returns normally still closes the port.

These ports have no connection to the console, file system, DOM or network.
Fetch request and response bodies do not provide port adapters.
Explicit memory I/O can use the direct emitter. Referring to a current-port
parameter selects the existing dynamic control runtime.

## Standard libraries

The default import is `(scheme base)` when no imports are present.
The compiler also recognizes `(scheme case-lambda)`, `(scheme lazy)`,
`(scheme char)`, `(scheme cxr)`, `(scheme complex)`, `(scheme inexact)`
and `(scheme time)`. See the [procedure inventory](javascript-base.md).

`(scheme char)` uses Ocotillo's Unicode tables for simple character
conversion and folding. Full string folding can expand a character into
several, so `(char-upcase #\ß)` returns `#\ß` and
`(string-ci=? "Straße" "STRASSE")` returns `#t`. Character properties
and full string mappings also use the host Unicode implementation.
Newly assigned characters may differ across engine versions.

Use `current-jiffy` for elapsed time. The unit is one nanosecond,
as on Python. The clock uses `performance.now()`, whose resolution can
be coarser. `current-second` uses the wall clock with the same 37-second
TAI approximation as Python hosts without a TAI clock. The offset needs
updating if leap seconds change it.

## JSON

`(srfi 180)` reads and writes JSON independently of Fetch. Objects are
symbol-keyed association lists preserving key order and repeated keys.
Arrays are vectors, null is the symbol `null`, and integers remain exact.

```scheme
(import (scheme base) (srfi 180))
(define in (open-input-string "[9007199254740993,null]"))
(define out (open-output-string))
(json-write (json-read in) out)
(get-output-string out)  ; "[9007199254740993,null]"
```

`json-generator` and `json-fold` process one JSON value incrementally
from a textual port or character generator. `json-accumulator` accepts
the corresponding event stream. `json-write` validates and snapshots
the complete output before calling a destination. The streaming
procedures support Scheme callbacks through the existing continuation
driver. They do not require asynchronous JavaScript unless a dependency
uses suspension.

`json-lines-read` and `json-sequence-read` buffer one record at a time.
JSON text sequences recover at the next record separator after malformed
records. The record decoder and Fetch body consumers share a whole-value
parser subject to host nesting limits. Set `json-number-of-character-limit`
and `json-nesting-depth-limit` to bound untrusted input. Check `json-error?`
and `json-error-reason` in a handler.

## Other limits

List, vector and string mapping and iteration support callback re-entry,
as do custom comparisons for `member` and `assoc`. A finite input can bound
a traversal of a circular list.
Strings wrap arrays of Unicode code points, characters use JS strings, vectors
use arrays and the empty list is null.

Use well-typed calls. Some primitive type and literal mutation checks are
incomplete. Host-specific exception messages can differ. The public build target does not implement all R7RS semantics.
