# Working with multiple values

```scheme
(import (scheme base) (srfi 195) (srfi 210))
(define b (box 40 2))
(apply/mv + (unbox b))   ; 42
(list/mv 1 (values 2 3)) ; (1 2 3)
```
