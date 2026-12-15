### Reading a property during expansion

A macro can attach metadata to a name without changing its value.
Here a transformer reads a number while expanding a call.

```scheme
(import (scheme base) (srfi 211 syntax-case) (srfi 213))

(define widget 'button)
(define width #f)
(define-property widget width 80)

(define-syntax width-of
  (lambda (stx)
    (capture-lookup
      (lambda (lookup)
        (syntax-case stx ()
          ((_ id) (lookup #'id #'width)))))))

(width-of widget)  ; => 80
(let ()
  (define-property widget width 120)
  (width-of widget))  ; => 120
(width-of widget)  ; => 80
```

Property expressions are evaluated during expansion, not at runtime.
Both the target and key must be bound; a missing property returns `#f`.

A local property shadows the outer property in its body. An alias can
have its own properties, while aliases of the key select the same entry.
Importing the same property through two paths is valid. Independent
definitions of the same property conflict even if their values are equal.

Ocotillo supports lookup in low-level (including syntax-case), explicit-renaming, implicit-renaming and Lisp transformers.
For explicit renaming and Lisp macros, symbol arguments refer to the macro use site.
For implicit renaming, symbols refer to the macro definition site. Pass an
injected identifier to look up a binding at the use site. Syntactic closure transformers
use `(lookup target-env target key-env key)`. Each identifier is resolved
in the supplied environment, so the target and key can come from different scopes.
