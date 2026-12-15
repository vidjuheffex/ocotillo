;;> Use \code{(with-ellipsis marker form ...)} to select a repetition
;;> identifier for patterns and templates. Definitions splice like \code{begin}.
(define-library (srfi 211 with-ellipsis)
  (export with-ellipsis)
  (import (only ocotillo.lang.core with-ellipsis)))
