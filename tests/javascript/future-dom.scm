(import (scheme base) (ocotillo futures) (ocotillo fetch))
(cond-expand
  ((and javascript (library (ocotillo javascript))
        (library (ocotillo fetch)) (not python))
   (import (ocotillo javascript)))
  (else (syntax-error "expected standalone JavaScript target")))

(define document (js-global "document"))
(define button (.createElement document "button"))
(set! button.id "future-button")
(set! button.textContent "click")

(define job #f)
(define (clicked event)
  (set! button.textContent "pending")
  (set! job (async
    (response-text (fetch (string-append document.location.origin "/future-data")))))
  (set! button.textContent (await job)))

(.addEventListener button "click" clicked)
(.appendChild document.body button)
(define (wait-for-result) (await job))

(define (manual-rejected?)
  (guard (e ((fetch-error? e) #t))
    (fetch (string-append document.location.origin "/future-redirect")
           '((redirect . manual)))
    #f))

(define (load-json)
  (let ((r (fetch (string-append document.location.origin "/future-json"))))
    (if (response-ok? r) (cdr (car (response-json r))) 0)))
