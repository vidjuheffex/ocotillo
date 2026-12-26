(import (scheme base) (scheme cxr) (scheme write) (scheme process-context) (srfi 64)
        (sxml xpath-context--xlink) (sxml xlink-parser) (ssax parsing))

(test-begin "XPath context and XLink")
(define runner (test-runner-current))
(define tree (SSAX:XML->SXML (open-input-string "<root><item key='x'>hello</item><item>bye</item></root>") '()))
(test-equal '((item (@ (key "x")) "hello"))
            ((draft:xpath "/root/item[@key='x']") tree))
(test-equal '((root (item (@ (key "x")) "hello") (item "bye")))
            ((draft:xpath "/root/item[@key='x']/parent::*") tree))
(test-equal '(("x")) (map cdr ((draft:xpath "/root/item/@key") tree)))
(test-equal '((item "bye")) ((draft:xpath "//item[starts-with(., 'by')]") tree))
(test-equal 2 ((draft:xpath-expr "count(/root/item)") tree))
(let* ((ctx (car ((txpath/c "/root/item[1]" 2) tree))))
  (test-assert (sxml:context? ctx))
  (test-equal '(item (@ (key "x")) "hello") (sxml:context->node ctx))
  (test-equal '(root *TOP*) (map car (sxml:context->ancestors ctx))))

(let ((doc (xlink:parser (open-input-string
              "<!DOCTYPE root [<!ATTLIST item key ID #REQUIRED>]><root><item key='one'/></root>"))))
  (test-equal '((item (@ (key "one")))) ((draft:xpath-expr "id('one')") doc))
  (test-equal '("one") (map car (xlink:id-index doc))))

(let* ((doc (xlink:parser (open-input-string
              "<root xmlns:xlink='http://www.w3.org/1999/xlink'><link xlink:type='simple' xlink:href='target.xml'/></root>")))
       (doc-with-uri (xlink:set-uri "https://example.org/base.xml" doc))
       (arcs (xlink:arcs-declared-here doc-with-uri)))
  (test-equal "https://example.org/base.xml" (xlink:get-uri doc-with-uri))
  (test-equal 1 (length arcs))
  (test-assert (xlink:arc? (car arcs)))
  (test-assert (member "https://example.org/target.xml" (xlink:arcs-uris arcs)))
  (test-assert (xlink:elem-simple? (car ((draft:xpath "/root/link") doc-with-uri))))
  (let ((target (xlink:set-uri "https://example.org/target.xml"
                   (xlink:parser (open-input-string "<target>hello</target>")))))
    (test-equal '((target "hello"))
                (xlink:traverse-arcs arcs (list doc-with-uri target) 0))))

;; The tree-based parser must also recognize the standard attribute marker.
(let* ((doc (SSAX:XML->SXML (open-input-string
              "<root xmlns:xlink='http://www.w3.org/1999/xlink'><link xlink:type='simple' xlink:href='target.xml'/></root>") '()))
       (linked (SXML->SXML+xlink (xlink:set-uri "https://example.org/base.xml" doc))))
  (test-equal 1 (length (xlink:arcs-declared-here linked)))
  (test-assert (member "https://example.org/target.xml"
                       (xlink:arcs-uris (xlink:arcs-declared-here linked)))))

;; No implicit file or network fetch (the upstream WAK transport is a stub).
(test-error "resource retrieval not implemented" #t
            (sxml:document "https://example.org/doc.xml"))
(test-end "XPath context and XLink")
(exit (zero? (test-runner-fail-count runner)))
