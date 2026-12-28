;;> The same parameter objects and syntax are available from (scheme base).
;;> Calling a parameter with one argument converts and stores a new value
;;> in its innermost active binding, or in its global binding outside parameterize.
(define-library (srfi 39)
  (export make-parameter parameterize)
  (import (only (scheme base) make-parameter parameterize)))
