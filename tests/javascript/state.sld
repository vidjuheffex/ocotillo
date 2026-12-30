(define-library (state)
  (export total advance! step)
  (import (scheme base) (srfi 211 identifier-syntax))
  (begin
    (define total 0)
    (define delta 0)
    (define (advance!)
      (set! delta (+ delta 1))
      (set! total (+ total delta)))
    (define-syntax step
      (identifier-syntax
        (_ delta)
        ((set! _ value) (set! delta value))))))
