(define-library (conversions)
  (export label)
  (import (scheme base))
  (begin
    (define (label digits)
      (let ((n (string->number digits 16)))
        (if n (string-append "Count: " (number->string (+ n 1))) "invalid")))))
