(import (scheme base) (scheme cxr) (scheme process-context) (srfi 64)
        (ssax parsing) (ssax multi-parser) (htmlprag)
        (sxml sxml-tools) (sxml sxpath) (sxml ddo-txpath)
        (sxml txpath) (sxml serializer) (sxml xlink-parser)
        (sxml xpath-context--xlink))

(test-begin "Parser interoperability")
(define runner (test-runner-current))
(define markup "<p><a href=\"next.html\">Next</a></p>")
(define xml (ssax:xml->sxml (open-input-string markup) '()))
(define html (html->sxml markup))
(test-equal xml html)
(for-each
  (lambda (doc)
    (let ((a (car ((txpath "//a[@href]") doc))))
      (test-equal "next.html" (sxml:attr a 'href))
      (test-equal '((href "next.html")) ((sxpath '(p a @ href)) doc))
      (test-equal markup (srl:sxml->xml-noindent doc))
      (test-equal markup (shtml->html doc))))
  (list xml html))
(define base "https://example.org/a/doc.xml?old")
(define linked (SHTML->SHTML+xlink (xlink:set-uri base html)))
(test-assert (member "https://example.org/a/next.html"
                     (xlink:arcs-uris (xlink:arcs-declared-here linked))))
(test-equal base (xlink:get-uri linked))
(test-equal markup (srl:sxml->xml-noindent linked))

;; The multi-parser can put @@ directly after *TOP*, without an empty @.
;; Use the universal accessor for these non-normalized documents.
(for-each
  (lambda (options)
    (let* ((parse (apply ssax:multi-parser options))
           (doc (parse (open-input-string
                  "<!DOCTYPE r [<!ATTLIST i id ID #REQUIRED>]><r><i id='a'>A</i></r>")))
           (item (car ((ddo:txpath "/r/i") doc)))
           (index (assq 'id-index (sxml:aux-list-u doc))))
      (test-assert (eq? item (cdadr index)))
      (test-assert (eq? item (car ((ddo:xpath-expr "id('a')") doc))))
      (test-equal "<r><i id=\"a\">A</i></r>" (srl:sxml->xml-noindent doc))))
  '((id) (parent id) (id xlink) (parent id xlink)))

;; Exercise the same SRFI 275 path used when assigning a base to parsed arcs.
(for-each
  (lambda (case)
    (test-equal (car case) (cadr case)
      (cadar (xlink:set-uri-for-sxlink-arcs base (list (list 'uri (car case)))))))
  '(("file.xml" "https://example.org/a/file.xml")
    ("https://other.example/z" "https://other.example/z")
    ("#anchor" "https://example.org/a/doc.xml?old#anchor")
    ("?page=2" "https://example.org/a/doc.xml?page=2")
    ("" "https://example.org/a/doc.xml?old")
    ("../next" "https://example.org/next")
    ("a%20b" "https://example.org/a/a%20b")
    ("urn:example:test" "urn:example:test")))

(let ((port (open-input-bytevector #u8(42 43))))
  (read-u8 port)
  (test-equal 1 (xlink:get-port-position port))
  (close-port port)
  (test-equal "unknown" (xlink:get-port-position port)))
(test-end "Parser interoperability")
(exit (zero? (test-runner-fail-count runner)))
