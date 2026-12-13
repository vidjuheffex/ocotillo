;;> Opt-in definition shorthand for procedures returning procedures.
(define-library (srfi 219)
  (export (rename higher-define define))
  (import (scheme base))
  (begin
    (define-syntax higher-define
      (syntax-rules ()
        ((_ ((head . outer) . inner) body ...)
         (higher-define (head . outer) (lambda inner body ...)))
        ((_ (name . args) body ...)
         (define name (lambda args body ...)))
        ((_ name expression)
         (define name expression))))))
