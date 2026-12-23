(define-library (wak private r5rs-compat)
  (export exact->inexact inexact->exact delay force quotient remainder modulo)
  (import (scheme base) (scheme lazy))
  (begin
    (define exact->inexact inexact)
    (define inexact->exact exact)))
