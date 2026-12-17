(define-library (srfi 288 r7rs)
  (export error-object? read-error? file-error?
          error-object-message error-object-irritants)
  (import (scheme base)))
