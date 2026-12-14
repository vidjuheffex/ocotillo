# Evaluating Scheme data

`(scheme eval)` evaluates an expression or definition held as data.

```scheme
(import (scheme base) (scheme eval) (scheme repl))
(eval '(* 6 7) (environment '(scheme base)))                ; 42
(eval '(define answer 42) (interaction-environment))        ; defines answer here
```

`(environment import-set ...)` makes a new environment each time, holding
only what the import sets name. Definitions evaluated in one stay in it, and
it's released once nothing uses it. `(interaction-environment)` is the
importing program, library or REPL. The expression is compiled the way source
text is, so it can be anything a program can write, and the datum has to be
one the reader can produce. Other objects inside it, such as records and
closures, generally fail to compile.
