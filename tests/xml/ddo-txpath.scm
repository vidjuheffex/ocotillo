(import (scheme base) (scheme cxr) (scheme process-context) (srfi 64)
        (ssax parsing) (sxml txpath) (sxml ddo-txpath)
        (sxml xpath-context--xlink))

(test-begin "DDO TXPath")
(define runner (test-runner-current))
(define doc
  (ssax:xml->sxml
    (open-input-string
      "<r xmlns:p='urn:test'><g><i>A</i><i>A</i></g><g><i id='b'>B</i></g><p:i/></r>")
    '()))
(define ns '((q . "urn:test")))
(define items ((txpath "//i") doc))
(for-each
  (lambda (path)
    (test-equal path ((txpath path ns) doc) ((ddo:txpath path ns) doc)))
  '("/r/g/i" "//i[@id]" "//i/@id" "//q:i" "//missing"
    "/r/g/i[1]" "/r/g/i[last()]" "//i[position()=2]"
    "//i[starts-with(., 'B')]" "//g[i[@id='b']]"))
(test-equal 3 ((ddo:xpath-expr "count(//i)") doc))
(let ((id (ddo:generate-pred-id)))
  (test-assert (symbol? id))
  (test-assert (not (eq? id (ddo:generate-pred-id)))))
(test-equal (list (cadr doc))
            ((ddo:txpath "/r[g[i[@id[self::node()[.='b']]]]]") doc))
(test-equal items ((ddo:sxpath '(r g i)) doc))
(test-equal (cddr items) ((ddo:txpath "//i[@id=$wanted]") doc '((wanted . "b"))))
(test-equal ((txpath "//g") doc) ((ddo:txpath "//i/parent::g") doc))
(test-equal items ((ddo:txpath "/r/descendant-or-self::*/descendant::i") doc))
;; Both branches select the second i. The first i has the same content.
(define union ((ddo:xpath-expr "//i[2] | //i | //i[@id]") doc))
(test-equal 3 (length union))
(test-assert (eq? (car items) (car union)))
(test-assert (eq? (cadr items) (cadr union)))
(test-assert (eq? (caddr items) (caddr union)))
(define ctx (car ((ddo:txpath "//i[@id]" -1) doc)))
(test-assert (eq? (caddr items) (sxml:context->node ctx)))
(test-equal '(g r *TOP*) (map car (sxml:context->ancestors ctx)))
(test-end "DDO TXPath")
(exit (zero? (test-runner-fail-count runner)))
