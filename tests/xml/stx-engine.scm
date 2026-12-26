(import (scheme base) (scheme cxr) (scheme process-context) (srfi 64)
        (ssax multi-parser) (htmlprag) (sxml sxml-tools) (sxml sxpath)
        (sxml stx-engine) (sxml serializer))

(test-begin "STX engine")
(define runner (test-runner-current))
(define doc
  ((ssax:multi-parser 'parent)
    (open-input-string
      "<page><title id='a'>A &amp; B</title><p>Hi <b>there</b>!</p></page>")))
(define (wrap name)
  (lambda (node rules root env)
    (cons name (stx:apply-templates (sxml:content node) rules root env))))
(define title-rule
  (list (sxpath '(page title))
        (lambda (node rules root env)
          (list 'h1 (list '@ (list 'id (sxml:attr node 'id)))
                (string-append env (sxml:text node))))))
(define rules
  (sxml:stylesheet title-rule
                   (list 'title (wrap 'fallback))
                   (list 'page (wrap 'article))
                   (list 'p (wrap 'p))
                   (list 'b (wrap 'strong))))
(define (render tree)
  (stx:apply-templates tree rules tree "Section "))
(test-assert (eq? title-rule (stx:find-template (car ((sxpath '(page title)) doc)) (cddr rules) doc)))
(test-equal #f (stx:find-template (cadr doc) (list title-rule) doc))
(test-equal '("unmatched") (stx:apply-templates '(span "unmatched") (sxml:stylesheet) doc #f))
(test-equal '() (render '()))
(test-equal '((article (h1 (@ (id "a")) "Section A & B")
                        (p "Hi " (strong "there") "!")))
            (render doc))
(test-equal "<article><h1 id=\"a\">Section A &amp; B</h1><p>Hi <strong>there</strong>!</p></article>"
            (srl:sxml->html-noindent (render doc)))
(test-equal "<p>Hi <strong>there</strong>!</p>"
            (srl:sxml->html-noindent (render (sxml:add-parents (html->sxml "<p>Hi <b>there</b>!</p>")))))
(test-error #t (render 42))
(test-end "STX engine")
(exit (zero? (test-runner-fail-count runner)))
