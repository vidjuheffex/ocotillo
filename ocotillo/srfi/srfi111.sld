;;> Shares the multiple-value-aware box type and procedures with SRFI 195.
(define-library (srfi 111)
  (export box box? unbox set-box!)
  (import (srfi 195)))
