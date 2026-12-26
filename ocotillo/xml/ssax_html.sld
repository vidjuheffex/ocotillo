;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (ssax html)
  (export
    SXML->HTML
    string->goodHTML
    enattr
    entag

    make-header
    make-navbar
    make-footer
    universal-conversion-rules
    universal-protected-rules
    alist-conv-rules
    find-Header
    generic-web-rules)
  (import (ssax private to-html)
          (ssax private to-html-ext)))
