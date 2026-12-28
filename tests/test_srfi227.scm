(import (scheme base) (srfi 64) (srfi 227))
(test-group "SRFI 227"
  (test-equal 5 ((opt*-lambda (x (y (+ x 1))) (+ x y)) 2))
  (test-equal 3 (let-optionals '(3) ((x 0)) x)))
