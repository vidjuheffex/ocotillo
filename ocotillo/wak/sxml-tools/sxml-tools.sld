;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (wak sxml-tools sxml-tools)
  (export
    sxml:attr-list-node
    sxml:attr-as-list
    sxml:aux-list-node
    sxml:aux-as-list
    sxml:find-name-separator
    sxml:error
    sxml:empty-element?
    sxml:shallow-normalized?
    sxml:normalized?
    sxml:shallow-minimized?
    sxml:minimized?
    sxml:name
    sxml:element-name
    sxml:node-name
    sxml:ncname
    sxml:name->ns-id
    sxml:content
    sxml:text
    sxml:content-raw
    sxml:attr-list-u
    sxml:aux-list
    sxml:aux-list-u
    sxml:aux-node
    sxml:aux-nodes
    sxml:attr
    sxml:attr-from-list
    sxml:num-attr
    sxml:attr-u
    sxml:ns-list
    sxml:ns-id->nodes
    sxml:ns-id->uri
    sxml:ns-uri->nodes
    sxml:ns-uri->id
    sxml:ns-id
    sxml:ns-uri
    sxml:ns-prefix
    sxml:change-content!
    sxml:change-content
    sxml:change-attrlist
    sxml:change-attrlist!
    sxml:change-name!
    sxml:change-name
    sxml:add-attr
    sxml:add-attr!
    sxml:change-attr
    sxml:change-attr!
    sxml:set-attr
    sxml:set-attr!
    sxml:add-aux
    sxml:add-aux!
    sxml:squeeze!
    sxml:squeeze
    sxml:clean
    select-first-kid
    sxml:node-parent
    sxml:add-parents
    sxml:lookup
    sxml:attr->xml
    sxml:string->xml
    sxml:sxml->xml
    sxml:attr->html
    sxml:string->html
    sxml:non-terminated-html-tag?
    sxml:sxml->html)
  (import
    (scheme base)
    (scheme cxr)
    (scheme char)
    (scheme write)
    (scheme process-context)
    (only (srfi 1) filter)
    (only (srfi 13) string-index-right)
    (wak sxml-tools sxpathlib)
    (wak ssax private output)
    (wak ssax private util))

  (include "upstream/sxml-tools.scm")
)
