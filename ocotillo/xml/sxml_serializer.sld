;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml serializer)
  (export
    srl:map-append
    srl:apply-string-append
    srl:assoc-cdr-string=
    srl:member-ci
    srl:mem-pred
    srl:char-nl
    srl:newline
    srl:select-kids
    srl:separate-list
    srl:clean-fragments
    srl:display-fragments-2nesting
    srl:split-name
    srl:atomic->string
    srl:empty-elem?
    srl:conventional-ns-prefixes
    srl:namespace-assoc-for-elem
    srl:ns-assoc-for-top
    srl:extract-original-prefix-binding
    srl:update-space-specifier
    srl:normalize-sequence
    srl:xml-char-escaped
    srl:string->cdata-section
    srl:escape-alist-char-data
    srl:escape-alist-att-value
    srl:escape-alist-html-att
    srl:string->escaped
    srl:string->char-data
    srl:string->att-value
    srl:string->html-att
    srl:shtml-entity->char-data
    srl:qname->string
    srl:attribute->str-lst
    srl:namespace-decl->str-lst
    srl:comment->str-lst
    srl:processing-instruction->str-lst
    srl:name->qname-components
    srl:construct-start-end-tags
    srl:node->nested-str-lst-recursive
    srl:display-node-out-recursive
    srl:make-xml-decl
    srl:top->nested-str-lst
    srl:display-top-out
    srl:sxml->string
    srl:display-sxml
    srl:parameterizable
    srl:sxml->xml
    srl:sxml->xml-noindent
    srl:sxml->html
    srl:sxml->html-noindent)
  (import
    (scheme base)
    (scheme cxr)
    (scheme char)
    (scheme file)
    (scheme write)
    (only (srfi 1) filter)
    (rename (only (srfi 1) partition) (partition srl:separate-list))
    (rename (only (srfi 1) append-map find-tail)
            (append-map srl:map-append) (find-tail srl:mem-pred))
    (rename (only (srfi 152) string-concatenate)
            (string-concatenate srl:apply-string-append)))

  (begin
    (define (assertion-violation who message . irritants)
      (apply error message who irritants)))
  (include "sxml-tools/upstream/serializer.scm")
)
