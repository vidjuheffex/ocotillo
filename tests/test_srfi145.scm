(import (scheme base) (srfi 64) (srfi 145))
(test-group "SRFI 145"
  (test-equal 42 (assume 42 (error "lazy")))
  (test-error (assume #f "failure")))
