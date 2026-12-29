# JavaScript compilation target

Ocotillo can compile a supported subset of Scheme to a standalone ES module.
Python is needed to build the module, not to execute it. The JavaScript target
remains experimental; it does not yet provide full R7RS library coverage.
The target-only `(ocotillo javascript)` library provides explicit host interoperation.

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
unsupported. Avoid conflicting imports and mutation of library bindings.

## JavaScript interoperability

The target-only `(ocotillo javascript)` library is an explicit boundary to
the host. It neither imports Python modules nor changes Scheme's ordinary
procedure application, truthiness or numeric operations. Its bindings may
be renamed, prefixed, or imported through Scheme libraries.

### Native ES modules and globals

```scheme
(import (scheme base)
        (ocotillo javascript)
        (rename (ocotillo javascript |node:path|) (namespace path)))

(js->scheme
  (js-invoke path "basename" (scheme->js "/tmp/example.scm")))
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

### Foreign values and conversion

Every value obtained through a host operation is an opaque JavaScript
value, even a JavaScript boolean, Number, BigInt, string, null or undefined.
Host objects and functions retain their identity. Do not use an opaque
value as a Scheme number, string, vector or procedure. Convert where the
boundary is crossed.

| Procedure | Semantics |
| --- | --- |
| `(js-value? x)` | Whether x is an opaque host value |
| `(scheme->js x)` | Boolean, string, character, exact integer (BigInt), or inexact real (Number) |
| `(scheme->js-number x)` | Inexact real or safe exact integer to Number; rejects integers outside the safe range |
| `(js->scheme x)` | Host boolean, string, BigInt (exact) or Number (inexact) |
| `(js-null)`, `(js-undefined)` | Distinct opaque values |
| `(js-null? x)`, `(js-undefined? x)` | Test those distinct values |
| `(js-eq? a b)` | JavaScript Object.is on two foreign values |
| `(vector->js-array xs)` | Shallow array of explicitly converted foreign values |
| `(js-array->vector xs)` | Shallow Scheme vector of opaque array elements |

No implicit conversion of arbitrary objects, rational numbers, complex
numbers or cyclic containers is performed. A JavaScript string converts
to a Scheme string, not a character. Foreign false is not Scheme false;
convert it before a Scheme conditional. Values produced by separate
standalone modules cannot be exchanged as opaque wrappers without an
explicit host-level interface.

### Object operations

| Procedure | Semantics |
| --- | --- |
| `(js-ref object name)` | Read property; name is a Scheme string |
| `(js-set! object name value)` | Write property, return foreign undefined |
| `(js-call function arg ...)` | Call with undefined receiver |
| `(js-invoke object name arg ...)` | Call method with original receiver as this |
| `(js-new constructor arg ...)` | Construct native object |
| `(js-callback procedure)` | Adapt a Scheme procedure to a native function |

Arguments and property values must already be opaque JavaScript values.
Operations do not silently accept raw Scheme values. Property names are
Scheme strings; use a string form for numeric indices. Host operation
failures include their operation and original message; in CPS mode they
are delivered to Scheme exception handlers as errors. Loader failures
are native ES module loader errors.

### Browser callbacks

```scheme
(import (scheme base) (ocotillo javascript))

(define document (js-global "document"))
(define button
  (js-invoke document "createElement" (scheme->js "button")))

(js-set! button "textContent" (scheme->js "Click me"))
(js-invoke button "addEventListener" (scheme->js "click")
  (js-callback
    (lambda (event)
      (js-set! button "textContent" (scheme->js "Clicked"))
      (js-undefined))))
(js-invoke (js-ref document "body") "appendChild" button)
```

A callback receives opaque arguments and must return an opaque value
(including `js-undefined` for a void callback). The same Scheme procedure
maps to the same native callback, so APIs such as removeEventListener can
reuse it. The native callback receiver is not supplied as an argument.
Both direct and CPS callbacks use the corresponding trampoline. A CPS
callback is a new JavaScript invocation with its own dynamic control
scope, so it cannot restore an earlier callback's or caller's
continuation, parameter bindings, or exception handlers. A continuation
captured and invoked inside one callback retains ordinary supported
Scheme behavior. The FFI does not provide await, Promise integration,
dynamic module loading, or automatic conversion of callback arguments.

The FFI is emitted only when used. Explicit conversions to Scheme
numbers select the wider numeric runtime. The virtual target-only
libraries are not installed as Python libraries, and are not yet
discoverable by the Python language server or cond-expand library tests.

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
Integer-only arithmetic omits the wider numeric runtime. Extreme magnitudes,
nonfinite values, signed zero and host string formatting can differ from
Ocotillo. Transcendental functions are outside this subset.

## Other limits

The implicit import is (scheme base) when no imports are present. The
standard import set includes selected bindings from (scheme base), (scheme
char), (scheme complex), (scheme case-lambda) and (scheme lazy).
See javascript_runtime.py and javascript_numbers.py for the procedure lists.
Strings wrap arrays of Unicode code points, characters use JS strings, vectors
use arrays and the empty list is null. Case conversion uses host Unicode tables.

Use well-typed calls. Some primitive type and literal mutation checks are
incomplete. Host-specific exception messages can differ. The public build target does not implement all R7RS semantics.
