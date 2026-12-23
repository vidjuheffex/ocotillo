;; R7RS provides the same binding directly.
(define-library (wak private define-values)
  (export define-values)
  (import (only (scheme base) define-values)))
