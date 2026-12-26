(import (scheme base) (scheme process-context) (srfi 64)
        (ssax parsing) (sxml guides))

(test-begin "SXML guides")
(define runner (test-runner-current))
(define (parse source) (ssax:xml->sxml (open-input-string source) '()))
(define source "<r><a k='1'/><a k='2' v='3'><a/></a><b/></r>")
(define doc (parse source))
(define paths '((r) (r a) (r a @ k) (r a @ v) (r a a) (r b)))
;; The two entry points enumerate the same paths in different orders.
(for-each
  (lambda (guide)
    (test-equal (length paths) (length guide))
    (for-each (lambda (path) (test-assert (member path guide))) paths))
  (list (sxml-guide-flat doc) (xml-guide-flat (open-input-string source))))
(test-equal '((r (a (@ (v) (k)) (a)) (b))) (sxml-guide doc))
(test-equal '((r b) (r)) (sxml-guide-flat doc '(a)))
(test-equal '() (sxml-guide-flat '(*TOP*)))
(test-equal '() (sxml-guide '()))
(test-equal '((r)) (xml-guide-flat (open-input-string "<r/>")))
(define ns "<r xmlns:p='urn:p'><p:a p:k='1'/><p:a p:k='2'/></r>")
;; SSAX event handlers receive resolved names as pairs. SSAX->SXML joins
;; the namespace identifier and local part into a single symbol.
(test-equal '((r (urn:p:a (@ (urn:p:k))))) (sxml-guide (parse ns)))
(test-equal '((r) (r (urn:p . a) @ (urn:p . k)) (r (urn:p . a)))
            (xml-guide-flat (open-input-string ns)))
(test-end "SXML guides")
(exit (zero? (test-runner-fail-count runner)))
