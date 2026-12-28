(import (scheme base) (srfi 64) (prefix (srfi 5) extended:))
(test-group "SRFI 5"
  (test-equal '(1 2 3) (extended:let (loop (x 1) xs 2 3) (cons x xs))))
