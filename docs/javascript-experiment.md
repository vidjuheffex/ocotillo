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

## Scope

- The default import is (scheme base) when there are no import declarations.
  Explicit imports support only, except, prefix and rename. The target supports
  selected procedures from (scheme base) and (scheme char). See PROCEDURES in
  ocotillo/lang/javascript_runtime.py for the collection operations.
- Supply application libraries as source strings keyed by tuples of Scheme
  name components. Each reachable library initializes once per evaluation.
  Use local value definitions for exports. Cycles, syntax exports, re-exports,
  automatic filesystem discovery and arbitrary host libraries are unsupported.
- Tail calls, including indirect calls and apply, return a pending call to an
  iterative driver. Non-tail recursion still consumes the JS stack.
- Integers use BigInt. Scheme strings wrap arrays of Unicode code points,
  characters use JS strings, vectors use arrays, and the empty list is null.
  Case conversion uses the host JS Unicode tables.
- Use well-typed, fixed-arity procedures and valid arguments. Arity, type,
  import conflict and literal mutation checks are incomplete. There is no
  general numeric tower, continuation support, or public CLI for this target.
  The emitter is experimental and does not implement all R7RS semantics.
