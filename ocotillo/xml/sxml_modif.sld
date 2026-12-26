;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml modif)
  (export
    sxml:modification-error
    sxml:separate-list
    sxml:assert-proper-attribute
    sxml:unite-annot-attributes-lists
    sxml:tree-trans
    sxml:transform-document
    sxml:lambdas-upd-specifiers->targets
    sxml:update-specifiers->lambdas
    modif:insert-following
    modif:insert-preceding
    modif:insert-into
    modif:rename
    modif:delete
    modif:delete-undeep
    sxml:modify
    sxml:clone
    sxml:clone-nset-except
    sxml:replace-next-with-lst!
    sxml:mutate-doc!
    sxml:nodes-to-mutate
    sxml:modify!)
  (import
    (scheme base) (scheme cxr) (only (srfi 1) filter)
    (rename (only (srfi 1) partition) (partition sxml:separate-list)) (srfi 2)
    (sxml sxpathlib)
    (sxml xpath-context--xlink)
    (sxml ddo-txpath)
    (sxml xpath-ast)
    (ssax private output))
  (include "sxml-tools/upstream/modif.scm"))
