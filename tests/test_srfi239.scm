(import (scheme base) (srfi 64) (srfi 239))
(test-group "SRFI 239"
  (test-equal 3 (list-case '(1 . 2) ((x . y) (+ x y)) (() #f))))
