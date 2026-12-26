(import (scheme base) (scheme process-context) (srfi 64)
        (ssax parsing) (htmlprag) (sxml ddo-txpath)
        (sxml modif) (sxml serializer))

(test-begin "Document example")
(define runner (test-runner-current))
(define doc
  (ssax:xml->sxml
    (open-input-string "<page><title id='intro'>A &amp; B</title></page>")
    '()))
(define heading (sxml:modify '("/page/title" rename h1)))
(define select (ddo:txpath "//h1[@id=$key]"))
(define nodes (select (heading doc) '((key . "intro"))))
(test-equal "<h1 id=\"intro\">A &amp; B</h1>"
            (srl:sxml->html-noindent (car nodes)))
(test-equal '((h1 (@ (id "intro")) "Hello"))
            (select (html->sxml "<h1 id='intro'>Hello</h1>") '((key . "intro"))))
(test-end "Document example")
(exit (zero? (test-runner-fail-count runner)))
