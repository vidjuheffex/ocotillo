# Classes

`(ocotillo classes)` is Ocotillo’s Python-backed class system. A class
describes a type. Its constructor creates instances. Pass the constructor
to `map` or keep the class in a table for later comparison.

Class names are values. For example, `point` below names the class and
`make-point` creates a point. You can also subclass a Python type and
override methods that Python calls.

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
parameters. The second selects a single parent and supplies arguments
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

### Initialization

Use `init` for work that needs the constructed instance. For example, a
range can put its endpoints in order once during construction.

```scheme
(import (scheme base) (ocotillo classes))

(define-class (interval a b) (<root>)
  (ivars (public low a) (public high b))
  (init
    (when (> low high)
      (let ((old-low low))
        (set! low high)
        (set! high old-low)))))

(define span (make-interval 10 3))
(list (interval-low span) (interval-high span))  ; (3 10)
```

Construction evaluates all fields from parent to child before running any
`init` expressions. Each class can supply one `init` clause. These clauses
run automatically from parent to child, once per instance. The constructor
returns the instance regardless of the last expression's value. An error
stops construction and skips the remaining clauses.

As in a method, `self` refers to the instance and field names refer to the
declaring class's storage. A parent initializer calling an overridden method
can see the child's fields, but the child's initializer has yet to run.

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

### Choosing a parent at run time

The first expression in the parent list runs once when the class is
defined. The remaining expressions supply parent arguments each time
you construct an instance. For example, `(base title)` uses the value
of a parameter. You can also write `((if draft? draft document) title)`.

```scheme
(import (scheme base) (ocotillo classes))

(define-class (document title) (<root>)
  (ivars (name title))
  (methods (caption () name)))

(define (decorate base)
  (define-class (fancy title) (base title)
    (methods (caption () (string-append "*" (super)))))
  (values fancy make-fancy))

(let-values (((cls build) (decorate document)))
  (caption (build "Notes")))     ; "*Notes"
```

Here `caption` is visible where `decorate` is defined. If the selected
parent implements that same method procedure, the new body overrides it.
This works through renamed imports and further subclasses. If the parent
has an unrelated method with the same spelling, the declaration introduces
a separate procedure. In that case calling `super` would fail.

Use `overrides` when the parent **must** support an operation or when
you want to pass the operation itself as an argument. It also avoids
introducing a second local binding if a computed parent and its method
are declared in the same definition group.

```scheme
(define (with-prefix base operation prefix)
  (define-class (prefixed title) (base title)
    (overrides (operation () (string-append prefix (super)))))
  (values prefixed make-prefixed))

(let-values (((cls build) (with-prefix document caption "1. ")))
  (caption (build "Notes")))     ; "1. Notes"
```

The class captures the procedure when defined and checks that the parent
implements that exact signature, including any rest parameter. An error
here occurs before you build an instance. Use `methods` for Python methods.
The `overrides` clause targets Scheme method procedures.

### Subclassing Python types

Use an imported Python type as the parent to give Python callers ordinary
bound methods. Here a Python list operation calls a Scheme override. The
override counts insertions and passes the work to the original method.

```scheme
(import (scheme base) (ocotillo classes) (ocotillo python)
        (only collections UserList))

(define-class (tracked-list items) (UserList (list->python-list items))
  (ivars (calls 0))
  (methods
    (insert (index value)
      (set! calls (+ calls 1))
      (super index value))
    (insert-count () calls)))

(define xs (make-tracked-list '(20)))
(.insert xs 0 10)                 ; Python method lookup
(insert xs 2 30)                  ; Scheme procedure
(.insert_count xs)                ; 2
(python-list->list xs.data)       ; (10 20 30)
(is-a? xs UserList)               ; #t
(eq? (object-class xs) tracked-list)  ; #t
```

Python sees a real subclass of `UserList`. Use `(object)` with
`(only builtins object)` when you want Python methods without a more
specific base. Classes rooted at `<root>` keep their methods in Scheme.
These are separate inheritance trees.

- Python names preserve case and replace hyphens with underscores.
  Renaming a Scheme import leaves the original Python name intact.
  Two methods cannot claim the same Python name. Every method in a
  Python-derived class is visible to Python, even if its Scheme binding
  is private to a library.
- One Python method dispatches the Scheme clauses by positional argument
  count. Use `super` to call the inherited implementation on the same
  instance. Python checks the availability and arity of native methods
  at runtime. Inherited Python methods alone do not satisfy Scheme
  interface declarations.
- The parent argument expressions run once. All Scheme fields are ready
  when Python's `__init__` runs, so it can call overrides. Scheme `init`
  clauses run afterward, from parent to child. Use `init` for work that
  needs the initialized Python object.
- This supports a single subclassable base with ordinary instance
  initialization. The parent arguments go to `__init__`. Classes needing
  special `__new__` arguments, keyword callbacks or incompatible slot
  layouts are outside this model. The runtime owns `__new__`, `__init__`,
  `__slots__` and its internal storage names.

### Interfaces

An interface lets unrelated classes share a method procedure. Each signature
lists a method name and its parameters, without a body or receiver.

```scheme
(import (scheme base) (ocotillo classes))

(define-interface labeled
  (label-text ()))

(define-interface editable-label labeled
  (rename! (text)))

(define-class (project name) (<root>)
  (implements editable-label)
  (ivars (title name))
  (methods
    (label-text () title)
    (rename! (text) (set! title text))))

(define-class (separator) (<root>)
  (implements labeled)
  (methods (label-text () "---")))

(define p (make-project "Working title"))
(rename! p "Final title")
(map label-text (list p (make-separator)))  ; ("Final title" "---")
```

An interface can extend one parent, which defaults to `<root-interface>`.
It inherits all parent signatures and can add new method names.
A class can implement several interfaces in one `(implements a b ...)`
clause. Methods inherited from a superclass count toward the requirements.
A subclass inherits the implementation and can override individual clauses
with the usual `super` behavior.

The expander checks that every required signature has an implementation.
Parameter names may differ. The number of required arguments and the
presence of a rest argument must match. When signatures overlap, the first
matching declaration in the interface wins, even if a class lists the bodies
in another order.

Interface names are syntax bindings. Export the interface and its method
procedures together. Renaming or prefixing those imports preserves dispatch.
Declaring an unrelated method with the same spelling does not implement the
interface.

## Design and compatibility

Ocotillo borrows its declaration syntax from
[Chez SOOP](https://github.com/cisco/ChezScheme/blob/main/mats/oop.ss)
by Oscar Waddell and R. Kent Dybvig. Class names are first-class values in
Ocotillo. Each evaluation of a class definition creates a distinct class,
even when it has no fields or methods. The expander checks constructor arity
for a known Scheme parent. For a computed Scheme parent the check happens
when the class definition runs.
