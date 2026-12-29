# Experimental JavaScript emitter

For trusted source, this private Python entry point returns one self-contained
JavaScript expression. The last Scheme expression supplies its value.
Run this from the repository root with Python and Node installed.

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
pending call to an iterative driver. Referencing `call/cc` or
`call-with-current-continuation` switches the linked program to continuation
passing. Saved continuations accept a single value and can be invoked more
than once. This subset excludes dynamic-wind, multiple values and jumps
across library initialization boundaries.

Exact integers use BigInt. The arithmetic helpers also support reduced exact
fractions, JS floating-point numbers and rectangular complex numbers.
Integer-only arithmetic omits the wider numeric runtime. Extreme magnitudes,
nonfinite values, signed zero and host string formatting can differ from
Ocotillo. Transcendental functions are outside this subset.

## Other limits

The implicit import is (scheme base) when no imports are present. Only selected
bindings from (scheme base), (scheme char) and (scheme complex) are implemented.
See javascript_runtime.py and javascript_numbers.py for the procedure lists.
Strings wrap arrays of Unicode code points, characters use JS strings, vectors
use arrays and the empty list is null. Case conversion uses host Unicode tables.

Use well-typed fixed-arity calls. Arity, type and literal mutation checks are
incomplete. The emitter has no public CLI and does not implement all R7RS
semantics.
