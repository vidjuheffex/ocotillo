;; Adapted from WAK SSAX 1f7fad4, ssax/private/tests/vSXML-tree-trans.scm.
(import (scheme base) (scheme cxr) (scheme process-context) (srfi 64)
        (ssax tree-trans) (ssax parsing)
        (prefix (sxml fragments) fragments:))

(test-begin "SSAX tree-trans")
(define runner (test-runner-current))

; Validation code for SXML-tree-trans.scm
;
; IMPORT
; SXML-tree-trans.scm and all of its imports
; Pretty-printer of trees (named pp)
; ,open sxml-tree-trans ppretty-prints coutputs assertions
;
; $Id: vSXML-tree-trans.scm,v 1.2 2004/07/07 16:02:31 sperber Exp $

(let* ((tree
        '(root
             (n1 (n11) "s12" (n13))
           "s2"
           (n2 (n21) "s22")
           (n3
            (n31 (n311))
            "s32"
            (n33 (n331) "s332" (n333))
            "s34")))
       (test
        (lambda (pred-begin pred-end expected)
          (let ((computed
                 (car (replace-range pred-begin pred-end (list tree)))))
            (test-equal expected computed))))
       )


  ; Remove one node, "s2"
  (test
   (lambda (node)
     (and (equal? node "s2") '()))
   (lambda (node) (list node))
   '(root (n1 (n11) "s12" (n13))
      (n2 (n21) "s22")
      (n3 (n31 (n311)) "s32" (n33 (n331) "s332" (n333)) "s34")))

  ; Replace one node, "s2" with "s2-new"
  (test
   (lambda (node)
     (and (equal? node "s2") '("s2-new")))
   (lambda (node) (list node))
   '(root (n1 (n11) "s12" (n13))
      "s2-new"
      (n2 (n21) "s22")
      (n3 (n31 (n311)) "s32" (n33 (n331) "s332" (n333)) "s34")))

  ; Replace one node, "s2" with "s2-new" and its brother (n-new "s")
  (test
   (lambda (node)
     (and (equal? node "s2") '("s2-new" (n-new "s"))))
   (lambda (node) (list node))
   '(root (n1 (n11) "s12" (n13))
      "s2-new" (n-new "s")
      (n2 (n21) "s22")
      (n3 (n31 (n311)) "s32" (n33 (n331) "s332" (n333)) "s34")))

  ; Remove everything from "s2" onward
  (test
   (lambda (node)
     (and (equal? node "s2") '()))
   (lambda (node) #f)
   '(root (n1 (n11) "s12" (n13))))

   ; Remove everything from "n1" onward
  (test
   (lambda (node)
     (and (pair? node) (eq? 'n1 (car node)) '()))
   (lambda (node) #f)
   '(root))

  ; Replace from n1 through n33
  (test
   (lambda (node)
     (and (pair? node)
          (eq? 'n1 (car node))
          (list node '(n1* "s12*"))))
   (lambda (node)
     (and (pair? node)
          (eq? 'n33 (car node))
          (list node)))
   '(root
        (n1 (n11) "s12" (n13))
      (n1* "s12*")
      (n3
       (n33 (n331) "s332" (n333))
       "s34")))
  )

(define doc
  (ssax:xml->sxml (open-input-string "<p>Hi <b>there</b>!</p>") '()))
(test-assert (eq? fragments:SRV:send-reply SRV:send-reply))
(test-assert (eq? pre-post-order post-order))
(test-equal '(*TOP* (p "Hi " (strong "there") "!"))
            (post-order doc
              (list (cons '*DEFAULT* list)
                    (cons '*TEXT* (lambda (tag text) text))
                    (cons 'b (lambda (tag . kids) (cons 'strong kids))))))
(test-equal '(p "Hi " (skip) "!")
            (pre-post-order (cadr doc)
              (list (cons '*DEFAULT* list)
                    (cons '*TEXT* (lambda (tag text) text))
                    (cons 'b (cons '*PREORDER* (lambda args '(skip)))))))
(test-equal 3 (foldts (lambda (count node) count)
                      (lambda (count total node) total)
                      (lambda (count leaf) (+ count 1))
                      0 doc))
(test-error #t (post-order doc '()))
(test-end "SSAX tree-trans")
(exit (zero? (test-runner-fail-count runner)))
