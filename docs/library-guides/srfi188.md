# Splicing syntax bindings

Unlike ordinary `let-syntax`, splicing forms introduce definitions into
the surrounding body while keeping their helper keywords local.

```scheme
(import (scheme base) (srfi 188))

(let ()
  (splicing-let-syntax
      ((make (syntax-rules () ((_ name) (define name 42)))))
    (make answer))
  answer) ; => 42
```

Use `splicing-letrec-syntax` when the local transformers need to refer to
one another or themselves. Definitions introduced by either form can
remain visible after the form ends, including exported library definitions.
The local helper keywords themselves do not escape.
