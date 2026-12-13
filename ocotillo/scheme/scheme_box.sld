;;> Re-exports the canonical \code{(srfi 111)} bindings.
(define-library (scheme box)
  (export box box? unbox set-box!)
  (import (srfi 111)))
