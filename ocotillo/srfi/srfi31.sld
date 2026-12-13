;;> Construct a recursively bound expression or procedure.
(define-library (srfi 31)
  (export rec)
  (import (scheme base))
  (begin
    (define-syntax rec
      (syntax-rules ()
        ((_ (name . args) body ...)
         (letrec ((name (lambda args body ...))) name))
        ((_ name expression)
         (letrec ((name expression)) name))))))
