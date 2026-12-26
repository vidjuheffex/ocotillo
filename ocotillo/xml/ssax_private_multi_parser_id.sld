;; ID indexing from the upstream SSAX multi-parser.
(define-library (ssax private multi-parser-id)
  (export id:process-s id:ignore-until id:read-n id:read-name
          id:process-literal id:to-small id:unite-id-attrs id:ignore-PI
          id:ignore-comment id:AttType-ID? id:process-DefaultDecl
          id:process-AttDef id:process-AttlistDecl id:process-markupdecl*
          id:process-ExternalID id:process-doctypedecl id:process-prolog
          id:read-external-dtd id:read-document-declaration SXML->SXML+id
          id:make-seed id:seed-attrs id:seed-index id:new-level-seed-handler
          id:finish-element-handler id:doctype-handler id:ending-action)
  (import (scheme base) (scheme char) (scheme cxr) (scheme file)
          (only (srfi 1) cons*) (sxml sxpathlib) (ssax private output))
  (begin
    ;; External resources are not fetched automatically. A resolver can
    ;; be supplied by a later resource-loading integration.
    (define (open-input-resource uri) #f))
  (include "ssax/upstream/id.scm"))
