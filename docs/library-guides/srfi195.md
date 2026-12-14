# Multiple-value boxes

The four common box procedures are identical across SRFI 111, SRFI 195
and `(scheme box)`. SRFI 111 and its Scheme facade do not export the new
introspection procedures; import SRFI 195 for those. A box is a record
containing mutable vector storage. Whole-box updates require its original
arity; unboxing returns the stored values through the existing multiple-value
machinery. No specialized zero-allocation representation is promised.

```scheme
(import (scheme base) (srfi 195))
(define b (box 40 2))
(box-arity b) ; 2
(call-with-values (lambda () (unbox b)) +) ; 42
```

See [SRFI 210](srfi210.md) for multiple-value composition.
