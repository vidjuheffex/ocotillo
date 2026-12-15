# Classes

A class describes a type. Its constructor creates instances. Pass the
constructor to `map` or keep the class in a table for later comparison.

```scheme
(import (scheme base) (ocotillo classes))

(define-class (point x y) (<root>)
  (ivars (public x x)
         (public y y)))

(define-class (pixel x y color) (point x y)
  (ivars (public immutable color color)))

(define p (make-pixel 10 20 'blue))
(point? p)                        ; #t
(point-x-set! p 15)
(point-x p)                       ; 15
(pixel-color p)                   ; blue
(eq? (object-class p) pixel)      ; #t
(subclass? pixel point)           ; #t
(map point-x (map make-point '(1 2) '(3 4)))  ; (1 2)
```

The first list in `define-class` gives the class name and fixed constructor
parameters. The second names a single Scheme parent and supplies arguments
for it. Use `(<root>)` for a base class. Parent fields initialize first.
Each instance evaluates its field expressions in order, like `let*`, so
later expressions can use earlier fields.

A field declaration ends with its name and initial value. The optional
modifiers are `public` or `private` and `mutable` or `immutable`, in either
order. Fields default to private and mutable. Public fields generate a
getter and, when mutable, a setter. A subclass can reuse a field name
without changing the parent's storage.

Use `(constructor build-point)`, `(predicate position?)` or
`(prefix "pos-")` to replace the default names. The prefix applies only to
field procedures, such as `pos-x` and `pos-x-set!`. The class value itself
is never a procedure. A library may export a class and omit its constructor.
Clients can still derive subclasses and initialize the parent through them.

This extension follows the declaration conventions of
[Chez SOOP](https://github.com/cisco/ChezScheme/blob/main/mats/oop.ss)
by Oscar Waddell and R. Kent Dybvig. It adds first-class class values.
Methods, interfaces, `init` clauses and foreign superclasses are unsupported.
