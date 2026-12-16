;;> The proposed SRFI 290 revision plus experimental readiness notifications.
(define-library (ocotillo futures)
  (export make-eager-future make-lazy-future touch async spawn await
          await-all future? future-ready? future-on-ready!)
  (import (srfi 290)))
