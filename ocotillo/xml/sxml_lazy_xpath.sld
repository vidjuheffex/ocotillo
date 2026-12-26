;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml lazy-xpath)
  (export
    lazy:or
    lazy:promise?
    lazy:null?
    lazy:map
    lazy:filter
    lazy:car
    lazy:cdr
    lazy:length
    lazy:result->list
    lazy:node->sxml
    lazy:reach-root
    lazy:contextset->nodeset
    lazy:recover-contextset
    lazy:find-proper-context
    lazy:output-siblings
    lazy:find-foll-siblings
    lazy:find-prec-siblings
    lazy:ancestor
    lazy:ancestor-or-self
    lazy:attribute
    lazy:child
    lazy:descendant
    lazy:descendant-or-self
    lazy:following
    lazy:following-sibling
    lazy:namespace
    lazy:parent
    lazy:preceding
    lazy:preceding-sibling
    lazy:self
    lazy:axis-consume-nodeset
    lazy:string
    lazy:boolean
    lazy:number
    lazy:string-value
    lazy:equality-cmp
    lazy:equal?
    lazy:not-equal?
    lazy:relational-cmp
    lazy:core-last
    lazy:core-position
    lazy:core-count
    lazy:core-id
    lazy:core-local-name
    lazy:core-namespace-uri
    lazy:core-name
    lazy:core-string
    lazy:core-concat
    lazy:core-starts-with
    lazy:core-contains
    lazy:core-substring-before
    lazy:core-substring-after
    lazy:core-substring
    lazy:core-string-length
    lazy:core-normalize-space
    lazy:core-translate
    lazy:core-boolean
    lazy:core-not
    lazy:core-true
    lazy:core-false
    lazy:core-lang
    lazy:core-number
    lazy:core-sum
    lazy:core-floor
    lazy:core-ceiling
    lazy:core-round
    lazy:ast-axis-specifier
    lazy:ast-location-path
    lazy:ast-absolute-location-path
    lazy:ast-relative-location-path
    lazy:ast-step
    lazy:ast-step-list
    lazy:ast-predicate
    lazy:ast-predicate-list
    lazy:ast-expr
    lazy:ast-or-expr
    lazy:ast-and-expr
    lazy:ast-equality-expr
    lazy:ast-relational-expr
    lazy:ast-additive-expr
    lazy:ast-multiplicative-expr
    lazy:ast-union-expr
    lazy:ast-path-expr
    lazy:ast-filter-expr
    lazy:ast-variable-reference
    lazy:ast-literal
    lazy:ast-number
    lazy:ast-function-call
    lazy:ast-function-arguments
    lazy:api-helper
    lazy:txpath
    lazy:xpath-expr
    lazy:sxpath)
  (import
    (scheme base) (scheme cxr) (scheme char) (scheme read)
    (rename (only (scheme lazy) delay force promise?) (promise? lazy:promise?))
    (rename (only (scheme base) exact inexact)
            (exact inexact->exact) (inexact exact->inexact))
    (only (srfi 1) filter) (srfi 2)
    (rename (only (srfi 13) string-index-right string-prefix? string-prefix-ci?)
            (string-index-right string-rindex))
    (sxml sxpathlib)
    (sxml sxpath-ext)
    (sxml xpath-parser)
    (sxml xpath-context--xlink)
    (sxml txpath)
    (sxml xpath-ast)
    (ssax private misc)
    (ssax private util)
    (ssax private output))
  (include "sxml-tools/upstream/lazy-xpath.scm"))
