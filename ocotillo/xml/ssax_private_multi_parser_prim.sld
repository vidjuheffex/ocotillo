;; Private helpers from the upstream SSAX multi-parser.
(define-library (ssax private multi-parser-prim)
  (export RES-NAME->SXML reverse-collect-str reverse-collect-str-drop-ws)
  (import (scheme base) (only (ssax private util) string-whitespace?))
  (include "ssax/upstream/ssax-prim.scm"))
