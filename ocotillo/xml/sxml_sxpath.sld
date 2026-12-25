;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml sxpath)
  (export
    sxpath
    if-sxpath
    if-car-sxpath
    car-sxpath
    sxml:id-alist)
  (import
    (scheme base)
    (scheme cxr)
    (srfi 2)
    (sxml sxml-tools)
    (sxml sxpathlib)
    (sxml sxpath-ext)
    (sxml txpath)
    (ssax private output))

  (include "sxml-tools/upstream/sxpath.scm")
)
