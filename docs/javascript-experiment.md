# JavaScript compilation target

Ocotillo can compile a supported subset of Scheme to a standalone ES module.
Python is needed to build the module, not to execute it. The JavaScript target
remains experimental; it does not yet provide full R7RS library coverage or
a general JavaScript FFI.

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
exported procedure are wrapped too. General conversion of host values,
callbacks, procedures embedded in collections and multiple values at the
JavaScript boundary is not provided. Unpack multiple values inside Scheme.

The same module can be imported from a browser's module script and served
as JavaScript over HTTP. There is no external runtime file to deploy. The
build accepts one program entry, `--library-path` and a `.mjs` (or `.js`)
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
The backend supports the finite, infinite and NaN predicates from
`(scheme inexact)`. Transcendental procedures and Scheme number formatting
remain outside the subset. Extreme inexact and complex calculations can
still differ with host floating-point behavior.

## Other limits

The implicit import is (scheme base) when no imports are present. The
standard import set includes selected bindings from (scheme base), (scheme
char), (scheme complex), (scheme inexact), (scheme case-lambda) and (scheme lazy).
See javascript_runtime.py and javascript_numbers.py for the procedure lists.
Strings wrap arrays of Unicode code points, characters use JS strings, vectors
use arrays and the empty list is null. Case conversion uses host Unicode tables.

Use well-typed calls. Some primitive type and literal mutation checks are
incomplete. Host-specific exception messages can differ. The public build target does not implement all R7RS semantics.
