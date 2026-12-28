(define-library (srfi 37)
  (import (scheme base) (scheme cxr))
  (export option option? option-names option-required-arg? option-optional-arg?
          option-processor args-fold)
  (include "37.scm"))
