;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (ssax private to-html)
  (export
    SXML->HTML
    string->goodHTML
    enattr
    entag)
  (import (scheme base) (scheme cxr)
          (ssax tree-trans)
          (only (ssax private output) nl)
          (only (ssax private util) make-char-quotator))
  (include "ssax/private/SXML-to-HTML.scm"))
