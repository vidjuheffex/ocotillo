;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (wak sxml-tools sxpath)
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
    (wak sxml-tools sxml-tools)
    (wak sxml-tools sxpathlib)
    (wak sxml-tools sxpath-ext)
    (wak sxml-tools txpath)
    (wak ssax private output))

  (include "upstream/sxpath.scm")
)
