;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (ssax private to-html-ext)
  (export
    make-header
    make-navbar
    make-footer
    universal-conversion-rules
    universal-protected-rules
    alist-conv-rules
    find-Header
    generic-web-rules)
  (import (except (scheme base) error) (scheme cxr) (scheme file)
          (ssax private to-html)
          (ssax tree-trans)
          (ssax private error)
          (ssax private output)
          (ssax private misc)
          (ssax private util))
  (begin
    ;; As in WAK, the file-reference rules only check for existence.
    (define (OS:file-length filename)
      (if (file-exists? filename) 1 0))
    (define error (make-errorer "(ssax private to-html-ext)"))
    (define (assert condition)
      (or condition (error "Assertion failed"))))
  (include "ssax/private/SXML-to-HTML-ext.scm"))
