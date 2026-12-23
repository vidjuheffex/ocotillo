(import (scheme base)
        (wak ssax parsing)
        (wak sxml-tools sxpathlib))

(define (check name expected actual)
  (unless (equal? expected actual)
    (error name expected actual)))

(define tree
  (ssax:xml->sxml
    (open-input-string "<root id=\"42\"><item>A</item><group><item>B</item></group></root>")
    '()))
(define root (cadr tree))
(define items ((node-closure (ntype?? 'item)) root))

(check "node selection" '((root (@ (id "42")) (item "A") (group (item "B"))))
       ((select-kids (ntype?? 'root)) tree))
(check "attributes" '((id "42")) (sxml:attr-list root))
(check "attribute axis" '((id "42")) ((sxml:attribute (ntype?? 'id)) root))
(check "child elements" '((item "A") (group (item "B"))) (sxml:child-elements root))
(check "descendants" '((item "A") (item "B")) items)
(check "position" '((item "B")) ((node-pos 2) items))
(check "parent" (list root) ((node-parent tree) (car items)))
(check "namespace match" #t ((ntype-namespace-id?? "urn:example") '(urn:example:item)))
(check "namespace mismatch" #f ((ntype-namespace-id?? "urn:other") '(urn:example:item)))
(check "attribute list is not an XPath node" #f (sxml:node? '(@ (id "42"))))
