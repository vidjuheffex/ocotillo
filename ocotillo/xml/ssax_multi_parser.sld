;; Upstream SSAX multi-parser, adapted to R7RS.
(define-library (ssax multi-parser)
  (export ssax:multi-parser)
  (import (scheme base) (scheme cxr) (scheme process-context)
          (only (srfi 1) cons*) (only (srfi 152) string-null?)
          (ssax parsing) (only (ssax raise) ssax:warn) (ssax private output) (ssax private error)
          (only (ssax private util) RES-NAME->SXML) (ssax private multi-parser-id)
          (sxml xlink-parser))
  (include "ssax/upstream/multi-parser.scm"))
