(import (scheme base) (scheme write) (sxml xlink-parser))
(define (check expected actual)
  (unless (equal? expected actual) (error "XLink mismatch" expected actual)))
(check 'http://www.w3.org/1999/xlink xlink:namespace-uri)
(check "https://example.org/doc.xml"
       (xlink:get-uri '(*TOP* (@@ (uri "https://example.org/doc.xml")))))
(check '((simple (from (uri "https://example.org/a/doc.xml"))
                 (to (uri "https://example.org/target.xml"))))
       (xlink:set-uri-for-sxlink-arcs "https://example.org/a/doc.xml"
          '((simple (from (uri)) (to (uri "../target.xml"))))))
(display "XLink parser tests passed\n")
