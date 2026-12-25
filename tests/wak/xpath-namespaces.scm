(import (scheme base)
        (wak ssax parsing)
        (wak sxml-tools xpath-parser)
        (wak sxml-tools txpath)
        (wak sxml-tools sxpath))
(define (check name expected actual)
  (unless (equal? expected actual) (error name expected actual)))
(define ns '((a . "urn:alpha") (b . "urn:beta") (d . "urn:default")))
(define tree
  (ssax:xml->sxml
   (open-input-string
    "<root xmlns:p='urn:alpha' xmlns:q='urn:beta'><p:item p:id='1'>A</p:item><q:item>B</q:item><item>C</item><group xmlns='urn:default'><item>D</item></group></root>")
   '()))
(define alpha '((urn:alpha:item (@ (urn:alpha:id "1")) "A")))
(define beta '((urn:beta:item "B")))
(check "prefix resolution" "urn:alpha" (txp:resolve-ns-prefix 'a ns))
(check "unknown prefix" #f (txp:resolve-ns-prefix 'missing ns))
(check "reserved xml prefix" "xml" (txp:resolve-ns-prefix 'xml ns))
(check "query prefix differs from XML prefix" alpha ((txpath "//a:item" ns) tree))
(check "same local name different URI" beta ((txpath "//b:item" ns) tree))
(check "unprefixed XPath excludes namespaced elements" '((item "C"))
       ((txpath "//item" ns) tree))
(check "default namespace via explicit query prefix" '((urn:default:item "D"))
       ((txpath "//d:item" ns) tree))
(check "namespace wildcard" alpha ((txpath "//a:*" ns) tree))
(check "namespaced attribute" '((urn:alpha:id "1"))
       ((txpath "//a:item/@a:id" ns) tree))
(check "namespaced attribute predicate" alpha
       ((txpath "//a:item[@a:id='1']" ns) tree))
(check "native SXPath qualified name" alpha
       ((sxpath '(// urn:alpha:item)) tree))
(check "string SXPath namespace binding" beta
       ((sxpath "//b:item" ns) tree))
(check "local-name" "item" ((sxml:xpath-expr "local-name(//a:item)" ns) tree))
(check "namespace-uri" "urn:alpha"
       ((sxml:xpath-expr "namespace-uri(//a:item)" ns) tree))
