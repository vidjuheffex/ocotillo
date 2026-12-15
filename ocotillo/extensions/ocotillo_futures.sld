;;> Re-export of SRFI 290 draft 1. Ordinary and executor futures
;;> share the same predicates and retrieval operations.
(define-library (ocotillo futures)
  (export future make-future future? touch async spawn await await-all future-ready?)
  (import (srfi 290)))
