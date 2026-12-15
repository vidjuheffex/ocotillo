# Identifier aliases

An alias shares an existing binding rather than copying its current value.

```scheme
(import (scheme base) (srfi 212))

(let ((count 1))
  (alias other count)
  (set! other 42)
  count) ; => 42

(alias choose if)
(choose #t 42 0) ; => 42
```

The target must already be bound. Aliases preserve lexical binding identity
even when the original name is shadowed. They can also refer to syntax-case
pattern variables, preserving their ellipsis depth, and to syntax parameters.
An alias and its target can have distinct identifier properties under SRFI 213.
