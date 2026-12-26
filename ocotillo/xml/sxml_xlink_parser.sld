;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (sxml xlink-parser)
  (export
    xlink:namespace-uri
    xlink:linkbase-uri
    xlink:make-small-seed
    xlink:make-full-seed
    xlink:seed-mode
    xlink:seed-sxlink-arcs
    xlink:seed-sxpointer
    xlink:seed-stack
    xlink:seed-locators+resources
    xlink:seed-arcs
    xlink:seed-declared-labels
    xlink:add-simple
    xlink:add-extended
    xlink:sxpointer->childseq
    xlink:sxpointer4sibling
    xlink:make-locator-or-resource
    xlink:resource-label
    xlink:resource-data
    xlink:add-locator
    xlink:add-resource
    xlink:make-arc-info
    xlink:arc-info-from
    xlink:arc-info-to
    xlink:arc-info-linkbase
    xlink:arc-info-position
    xlink:arc-info-data
    xlink:add-arc
    xlink:add-default-arc
    xlink:add-declared-label
    xlink:all-labels-declared
    xlink:construct-xlink-values
    xlink:values-type
    xlink:values-href
    xlink:values-role
    xlink:values-arcrole
    xlink:values-title
    xlink:values-show
    xlink:values-actuate
    xlink:values-label
    xlink:values-from
    xlink:values-to
    xlink:read-attributes
    xlink:read-SXML-attributes
    xlink:check-helper
    xlink:check-type-show-actuate-constraints
    xlink:general-start
    xlink:general-end
    xlink:none-start
    xlink:none-end
    xlink:simple-start
    xlink:simple-end
    xlink:extended-start
    xlink:extended-end
    xlink:locator-start
    xlink:locator-end
    xlink:resource-start
    xlink:resource-end
    xlink:arc-start
    xlink:arc-end
    xlink:get-port-position
    xlink:parser-error
    xlink:branch-helper
    xlink:replace-branch
    xlink:append-branch
    xlink:get-uri
    xlink:set-uri-for-sxlink-arcs
    xlink:new-level-seed-handler
    xlink:finish-element-handler
    xlink:ending-action
    SXML->SXML+xlink
    SHTML->SHTML+xlink)
  (import (scheme base) (scheme cxr) (scheme char) (scheme write)
          (only (srfi 1) cons* filter)
          (rename (only (srfi 13) string-index string-index-right) (string-index-right string-rindex))
          (only (srfi 192) port-has-port-position? port-position)
          (only (srfi 275 uri) string->uri uri->string)
          (only (srfi 275 normalize) resolve-uri)
          (sxml sxpathlib) (ssax private output))
  (begin
    ;; Preserve the fragment verbatim for XPointer, including any further #.
    (define (split-href href)
      (let ((i (string-index href #\#)))
        (if i
            (values (and (positive? i) (substring href 0 i))
                    (substring href (+ i 1) (string-length href)))
            (values href #f))))
    (define (ar:resolve-uri-according-base base reference)
      (uri->string (resolve-uri (string->uri base) (string->uri reference)))))
  (include "sxml-tools/upstream/xlink-parser.scm"))
