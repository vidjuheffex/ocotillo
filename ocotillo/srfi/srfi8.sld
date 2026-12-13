;;> Bind the values of a producer to lambda-style formals.
(define-library (srfi 8)
  (export receive)
  (import (scheme base))
  (begin
    (define-syntax receive
      (syntax-rules ()
        ((_ formals producer body ...)
         (call-with-values (lambda () producer)
                           (lambda formals body ...)))))))
