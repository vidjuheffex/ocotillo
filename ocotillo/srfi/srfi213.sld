;;> Attach an expansion-time value to an identifier with \code{define-property}.
;;> A transformer uses \code{capture-lookup} to obtain a two-argument lookup
;;> procedure. A missing property returns false. Both names must be bound.
(define-library (srfi 213)
  (export define-property capture-lookup)
  (import (only ocotillo.lang.core define-property)
          (only ocotillo.lang.expand capture-lookup)))
