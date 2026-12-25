;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (wak sxml-tools xpath-ast)
  (export
    txp:ast-operation-helper
    txp:ast-params
    txp:ast-res
    txp:ast-api-helper
    txp:xpath->ast
    txp:xpointer->ast
    txp:expr->ast
    txp:sxpath->ast
    txp:step?
    txp:step-axis
    txp:step-node-test
    txp:step-preds
    txp:construct-step)
  (import
    (scheme base)
    (scheme cxr)
    (scheme char)
    (scheme write)
    (srfi 2)
    (only (srfi 1) filter)
    (wak sxml-tools xpath-parser)
    (wak ssax private output))
                
  (include "upstream/xpath-ast.scm")
)
