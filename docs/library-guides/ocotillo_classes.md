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

### Methods and overrides

Call a method as a procedure, passing the instance first. The method's
formal parameters list only the remaining arguments. In its body, `self`
refers to the receiver and `set!` updates mutable fields of that instance.

```scheme
(import (scheme base) (ocotillo classes))

(define-class (counter initial) (<root>)
  (ivars (count initial))
  (methods
    (value () count)
    (increase! (amount)
      (set! count (+ count amount))
      (value self))
    (tick! () (increase! self 1))))

(define-class (step-counter initial step) (counter initial)
  (ivars (step step))
  (methods
    (increase! (amount) (super (* step amount)))))

(define c (make-step-counter 10 5))
(tick! c)             ; 15
(increase! c 2)       ; 25
(map value (list c (make-counter 0)))  ; (25 0)
```

Here `tick!` runs the parent body, but `(increase! self 1)` selects the
override because `self` still refers to the step counter. Inside the override,
`(super n)` calls the parent implementation of `increase!` on the same
instance. You can pass `super` to `apply` or return it as a procedure.

Each class has lexical access to its own fields. Use an inherited method or
a public accessor to reach a parent field. Constructor parameters are local
to construction, so store values needed by methods in fields.

A method can have several clauses with different argument counts. Fixed,
dotted and rest-only parameter lists work as in `lambda`. The first matching
clause wins. An override replaces a matching parameter count and keeps the
other clauses, including their order. A subclass cannot add a new argument
count to an inherited method. `super` accepts all the parent's clauses.

Export a method alongside the class to let other libraries override it.
Renaming that import preserves its identity. A method with the same name as
a hidden parent method introduces a separate procedure.

This extension follows the declaration conventions of
[Chez SOOP](https://github.com/cisco/ChezScheme/blob/main/mats/oop.ss)
by Oscar Waddell and R. Kent Dybvig. It adds first-class class values.
Interfaces, `init` clauses and foreign superclasses are unsupported.
