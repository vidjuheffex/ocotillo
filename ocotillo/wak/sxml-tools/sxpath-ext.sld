;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (wak sxml-tools sxpath-ext)
  (export
    sxml:string
    sxml:boolean
    sxml:number
    sxml:string-value
    sxml:id
    sxml:nested-loop-join
    sxml:list-head
    sxml:merge-sort
    sxml:merge-sort-join
    sxml:charlst->branch
    sxml:string->tree
    sxml:add-string-to-tree
    sxml:string-in-tree?
    sxml:radix-sort-join
    sxml:equality-cmp
    sxml:equal?
    sxml:not-equal?
    sxml:relational-cmp
    sxml:ancestor
    sxml:ancestor-or-self
    sxml:descendant
    sxml:descendant-or-self
    sxml:following
    sxml:following-sibling
    sxml:namespace
    sxml:preceding
    sxml:preceding-sibling)
  (import
    (scheme base)
    (scheme cxr)
    (scheme char)
    (scheme inexact)
    (scheme write)
    (scheme read)
    (rename (only (scheme base) exact inexact)
            (exact inexact->exact) (inexact exact->inexact))
    (wak sxml-tools sxpathlib)
    (wak sxml-tools sxml-tools)
    (wak ssax private misc)
    (wak ssax private output))
    
  (include "upstream/sxpath-ext.scm")
)
