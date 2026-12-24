;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (wak sxml-tools txpath)
  (export
    sxml:xpointer-runtime-error
    sxml:xpath-nodeset-filter
    sxml:arithmetic-eval
    sxml:core-last
    sxml:core-position
    sxml:core-count
    sxml:core-id
    sxml:core-local-name
    sxml:core-namespace-uri
    sxml:core-name
    sxml:core-string
    sxml:core-concat
    sxml:core-starts-with
    sxml:core-contains
    sxml:core-substring-before
    sxml:core-substring-after
    sxml:core-substring
    sxml:core-string-length
    sxml:core-normalize-space
    sxml:core-translate
    sxml:core-boolean
    sxml:core-not
    sxml:core-true
    sxml:core-false
    sxml:core-lang
    sxml:core-number
    sxml:core-sum
    sxml:core-floor
    sxml:core-ceiling
    sxml:core-round
    sxml:classic-params
    sxml:api-helper0
    sxml:classic-res
    sxml:api-helper
    sxml:xpath
    sxml:xpointer
    sxml:xpath-expr
    sxml:xpath+root+vars
    sxml:xpointer+root+vars
    sxml:xpath+root
    txpath
    sxml:api-index-helper
    sxml:xpath+index
    sxml:xpointer+index)
  (import
    (scheme base)
    (scheme cxr)
    (scheme char)
    (scheme inexact)
    (scheme write)
    (scheme read)
    (rename (only (scheme base) exact inexact)
            (exact inexact->exact) (inexact exact->inexact))
    (only (srfi 152) string-prefix? string-index-right)
    (wak sxml-tools xpath-parser)
    (wak sxml-tools sxml-tools)
    (wak sxml-tools sxpath-ext)
    (wak sxml-tools sxpathlib)
    (wak ssax private output)
    (wak ssax private util))

  (begin
    (define (string-rindex str ch)
      (string-index-right str (lambda (c) (char=? c ch))))
    (define (string-prefix-ci? prefix str)
      (string-prefix? (string-foldcase prefix) (string-foldcase str))))
  (include "upstream/txpath.scm")
)
