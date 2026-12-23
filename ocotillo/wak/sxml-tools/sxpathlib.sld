;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (wak sxml-tools sxpathlib)
  (export
    nodeset?
    as-nodeset
    sxml:element?
    ntype-names??
    ntype??
    ntype-namespace-id??
    sxml:complement
    node-eq?
    node-equal?
    node-pos
    sxml:filter
    take-until
    take-after
    map-union
    node-reverse
    node-trace
    select-kids
    node-self
    node-join
    node-reduce
    node-or
    node-closure
    sxml:node?
    sxml:attr-list
    sxml:attribute
    sxml:child
    sxml:parent
    node-parent
    sxml:child-nodes
    sxml:child-elements)
  (import
    (scheme base)
    (scheme cxr)
    (scheme char)
    (rename (only (srfi 152) string-index-right string-prefix?)
            (string-index-right string-rindex))
    (wak ssax private misc)
    (wak ssax private output)
    (rename (only (scheme write) write)
            (write pp)))

  (include "upstream/sxpathlib.scm")
)
