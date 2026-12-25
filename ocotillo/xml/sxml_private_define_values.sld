;; R7RS provides the same binding directly.
(define-library (sxml private define-values)
  (export define-values)
  (import (only (scheme base) define-values)))
