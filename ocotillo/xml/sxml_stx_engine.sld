;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

;;> Build a stylesheet with \code{sxml:stylesheet}. Each rule is a list
;;> of a symbol or matcher procedure and a handler. Procedure matchers
;;> walk up parent links. Prepare the tree with \code{sxml:add-parents}
;;> or parse it with \code{(ssax:multi-parser 'parent)} first.
(define-library (sxml stx-engine)
  (export
    stx:version
    sxml:stylesheet
    stx:apply-templates
    stx:find-template)
  (import
    (scheme base) (scheme cxr)
    (sxml sxml-tools)
    (sxml sxpathlib)
    (only (sxml sxpath) sxpath)
    (only (ssax private output) nl)
    (ssax private error))
  (begin
    (define stx:error (make-errorer "(sxml stx-engine)")))
  (include "sxml-tools/upstream/stx-engine.scm"))
