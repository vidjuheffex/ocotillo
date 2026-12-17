(define-library (srfi 288 base)
  (export define-condition-type condition? condition
          make-warning warning?
          make-message-condition message-condition? condition-message
          make-irritants-condition irritants-condition? condition-irritants
          make-serious-condition serious-condition?
          make-external-error external-error?
          make-assertion-violation assertion-violation?
          make-who-condition who-condition? condition-who
          assertion-violation external-error)
  (import (srfi 288)))
