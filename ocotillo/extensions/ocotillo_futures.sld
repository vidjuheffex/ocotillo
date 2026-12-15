;;> Re-export of the proposed SRFI 290 revision. Ordinary and executor futures
;;> share the same predicates and retrieval operations.
(define-library (ocotillo futures)
  (export make-eager-future make-lazy-future touch async spawn await
          await-all future? future-ready?)
  (import (srfi 290)))
