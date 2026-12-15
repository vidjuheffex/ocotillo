# Working with procedural macros

Import `(srfi 211)` for all eleven facilities or choose individual
sublibraries. Use `srfi-211` in `cond-expand` to test for the full set.

```scheme
(import (scheme base) (srfi 211))

(define-syntax collect
  (lambda (form)
    (syntax-case form ()
      ((_ x ...) #'(list x ...)))))

(collect 1 2 3)  ; => (1 2 3)
```

In the combined library, `identifier?` recognizes syntax identifiers.
Use `preidentifier?` for the broader predicate called `identifier?` in
the explicit-renaming and syntactic-closures libraries. The latter's
`identifier=?` is called `sc-identifier=?` in the combined library.

### Low-level syntax

A low-level transformer takes one syntax object and returns the syntax to
expand in its place. `unwrap-syntax` exposes a pair, vector, or literal and
preserves identifiers inside it. `(syntax template)`, abbreviated
`#'template`, gives template identifiers the bindings visible where the
template was written.

```scheme
(import (scheme base) (srfi 211 low-level))

(define-syntax singleton
  (lambda (form)
    (list #'list (cadr (unwrap-syntax form)))))

(let ((list #f) (x 42)) (singleton x))  ; => (42)
```

### Mixing identifiers and symbols

Use `(srfi 211 presyntax)` when a transformer mixes identifiers from its
input with literal symbols. `unwrap-presyntax` preserves lexical context.
Use `presyntax->datum` when you only need the names.

```scheme
(import (scheme base) (srfi 211 low-level) (srfi 211 presyntax))

(presyntax->datum (list #'list 'x))  ; => (list x)
```

### Identifier syntax

`identifier-syntax` makes a keyword that stands for an expression wherever
it's written alone. With two clauses it also says what `set!` of it does,
and matches the assigned form against a pattern:

```scheme
(import (scheme base) (srfi 211 identifier-syntax))

(define cell (vector 1))
(define-syntax count
  (identifier-syntax
    (_ (vector-ref cell 0))
    ((set! _ value) (vector-set! cell 0 value))))
(set! count (+ count 1))
count  ; => 2
```

Where it heads a form, `(count 1 2)` is `((vector-ref cell 0) 1 2)`. A
keyword with one clause can't be assigned. The `set!` in the second clause
has to be the one of `(scheme base)`, under whatever name it's imported.

### Explicit renaming

`er-macro-transformer` is a procedure that makes a transformer from a
procedure `(lambda (form rename compare) ...)`. `rename` gives a symbol, or
every symbol in a form, the meaning it has where the macro is defined, and
`compare` tells whether two identifiers mean the same.

A syntax definition accepts `syntax-rules`, `identifier-syntax`, or an
expression that yields a transformation procedure or transformer object. The expression is evaluated while the program is compiled, so a
procedure can make transformers and one transformer can serve several
keywords:

```scheme
(import (scheme base) (srfi 211 explicit-renaming))

(define (constant value)
  (er-macro-transformer
    (lambda (form rename compare) `(,(rename 'quote) ,value))))
(define-syntax seven (constant 7))
(seven)  ; => 7
```

### Creating a name in the caller's scope

`(construct-identifier identifier symbol)` of `(srfi 211 low-level)`
returns the identifier that `symbol` would be if it were written where
`identifier` was. Make a name with it from an identifier of the form, and
the name belongs to whoever wrote that identifier:

```scheme
(import (scheme base) (scheme cxr)
        (srfi 211 explicit-renaming)
        (only (srfi 211 low-level) identifier->symbol construct-identifier))

(define-syntax define-getter
  (er-macro-transformer
    (lambda (form rename compare)
      (let* ((name (cadr form))
             (text (symbol->string (identifier->symbol name)))
             (getter (string->symbol (string-append "get-" text))))
        `(,(rename 'define) (,(construct-identifier name getter))
          ,(caddr form))))))
(define-getter width 80)
(get-width)  ; => 80
```

With the symbol `getter` in the result instead, the name would belong to
whoever wrote the keyword `define-getter`. That is the same program when
the macro is used as above, and a different one when a template of
another macro writes `(define-getter name value)` with a `name` that its
own user gave it: then the symbol is a name of the template's, which its
user can't see, and `construct-identifier` makes the user's.

### Finding the module of a declaration

Ocotillo provides `(declaration-module)` for defining macros. Call it while
the ER transformer runs, where its expansion will introduce the definition.
It returns the module name as a string at module level (including inside a
top-level `begin`), or `#f` in a procedure or local `let` body. Calling it
outside an active ER transformer is an error.

```scheme
(import (scheme base) (scheme cxr) (srfi 211 explicit-renaming)
        (only ocotillo.lang.core declaration-module))

(define-syntax define-owner
  (er-macro-transformer
    (lambda (form rename compare)
      (list (rename 'define) (cadr form) (declaration-module)))))

(begin (define-owner count))
count                             ; => "__main__" in the main program
(let () (define-owner count) count) ; => #f
```

If `(library-a)` exports `define-owner` and `(library-b)` uses it, the
string names the module implementing `(library-b)`. The expander supplies
the invocation context directly. Module names compare equal with `equal?`
across evaluations under the same name, including fresh sessions named
`__main__`. If a macro generates a new lexical body around a definition,
invoke the querying macro inside that body to observe its scope.

### Variable transformers

`make-variable-transformer` accepts a low-level transformation procedure or
a transformer made by `er-macro-transformer`, `ir-macro-transformer`,
`sc-macro-transformer`, `rsc-macro-transformer` or `lisp-transformer` and enables assignment to its keyword.
`(set! keyword value)` is then a use of the macro, whose procedure gets the
whole `set!` form. The transformer it was given is left as it was.

```scheme
(import (scheme base) (scheme cxr)
        (srfi 211 explicit-renaming) (srfi 211 variable-transformer))

(define cell (vector 1))
(define-syntax place
  (make-variable-transformer
    (er-macro-transformer
      (lambda (form rename compare)
        (cond ((identifier? form) `(,(rename 'vector-ref) cell 0))
              ((compare (car form) (rename 'set!))
               `(,(rename 'vector-set!) cell 0 ,(caddr form)))
              (else `((,(rename 'vector-ref) cell 0) ,@(cdr form))))))))
(set! place 5)
place  ; => 5
```

A keyword whose transformer isn't a variable transformer can't be assigned:
`(set! when 1)` is a syntax error.

### Pattern matching with syntax-case

Import `(srfi 211 syntax-case)` to match syntax objects and compute the
expansion in Scheme. A guard after a pattern can reject the match. The
next clause then gets the same input.

```scheme
(import (scheme base) (srfi 211 syntax-case))

(define-syntax bind-one
  (lambda (stx)
    (syntax-case stx ()
      ((_ name value body ...)
       (identifier? #'name)
       #'(let ((name value)) body ...))
      (_ (syntax-violation 'bind-one "expected an identifier" stx)))))

(bind-one x 21 (+ x x))  ; => 42
```

Use `#'name` to access a matched identifier in a guard or expression.
`with-syntax` binds additional patterns to computed syntax. Quasisyntax
uses <code>#`</code> for a template, `#,` to insert a value and `#,@` to
splice a list of values. The library shares `syntax` and the three
identifier predicates with `(srfi 211 low-level)`. Both `_` and `...` can
appear in the literal list, as specified by SRFI 211.

### Choosing a repetition marker

When a macro generates another macro, use a different repetition marker
for the inner patterns and templates. The marker applies only inside
`with-ellipsis`. Definitions are visible afterward, just as with `begin`.

```scheme
(import (scheme base) (srfi 211 with-ellipsis) (srfi 211 syntax-case))

(with-ellipsis :::
  (define-syntax collect
    (lambda (form)
      (syntax-case form ()
        ((_ item :::) #'(list item :::))))))

(collect 1 2 3)  ; => (1 2 3)
```

An explicit marker on `syntax-rules` takes precedence over the enclosing
`with-ellipsis` marker.

### Legacy Lisp macros

`(srfi 211 define-macro)` is for compatibility with older code. The
procedure form receives the whole call as data. The shorthand binds just
the operands, before evaluation.

```scheme
(import (scheme base) (srfi 211 define-macro))

(define-macro (read-local) 'x)
(let ((x 42)) (read-local))  ; => 42

(define-macro show-call (lambda (form) (list 'quote form)))
(show-call (+ 1 2))          ; => (show-call (+ 1 2))
```

Symbols in the result take their meaning at the call site, so a local
binding can capture even a helper name. SRFI 211 deprecates this interface.

### Implicit renaming

With `(srfi 211 implicit-renaming)`, symbols in the output refer to the
macro definition site. Use `inject` to give a symbol the context of the
macro keyword at the call site. Identifiers from the input keep their
original bindings.

```scheme
(import (scheme base) (srfi 211 implicit-renaming))

(define x 7)
(define-syntax read-both
  (ir-macro-transformer
    (lambda (form inject compare)
      (list 'list 'x (inject 'x)))))

(let ((list #f) (x 42)) (read-both))  ; => (7 42)
```

`compare` tests whether two names refer to the same binding. A symbol
passed to it has the same meaning as a symbol in the output.

### Syntactic closures

[SRFI 211](https://srfi.schemers.org/srfi-211/srfi-211.html) names the
exports without prescribing their semantics. Ocotillo follows the
[MIT/GNU Scheme conventions](https://web.mit.edu/scheme/scheme_v9.2/doc/mit-scheme-ref/SC-Transformer-Definition.html).

An SC transformer receives the input form and the environment of the call.
Names in the output use the macro's definition environment by default.
Use `close-syntax` to preserve the meaning of a caller's expression.

```scheme
(import (scheme base) (srfi 211 syntactic-closures))

(define x 7)
(define-syntax read-both
  (sc-macro-transformer
    (lambda (form use)
      (list 'list 'x (close-syntax (cadr form) use)))))

(let ((x 42) (list #f)) (read-both x))  ; => (7 42)
```

An RSC transformer receives the definition environment and leaves output
in the caller's environment. With either convention,
`(make-syntactic-closure env free-names form)` leaves the listed names
available for binding by surrounding code. An empty list gives the same
result as `(close-syntax form env)`.

Use `capture-syntactic-environment` to run a callback when expansion reaches
its position in the output. This lets the callback see bindings introduced
by a generated `let`. Compare bindings with `(identifier=? env1 id1 env2 id2)`
and use `make-synthetic-identifier` for a fresh name.
