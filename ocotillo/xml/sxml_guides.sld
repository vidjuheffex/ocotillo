;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml guides)
  (export
    dgs:version
    dgs:fold
    dgs:find
    add-lp
    sxml-guide-flat
    sxml-guide
    xml-guide-flat)
  (import
    (scheme base) (only (srfi 1) filter)
    (rename (only (srfi 1) fold-right find) (fold-right dgs:fold) (find dgs:find))
    (ssax parsing) (only (ssax private output) nl))
  (include "sxml-tools/upstream/guides.scm"))
