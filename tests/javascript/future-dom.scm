(import (scheme base) (ocotillo javascript) (srfi 290))

(define document (js-global "document"))
(define button (.createElement document "button"))
(set! button.id "future-button")
(set! button.textContent "click")

(define job #f)
(define (clicked event)
  (set! button.textContent "pending")
  (set! job (async
    (define response (await (promise->future
      (js-call (js-global "fetch") "/future-data"))))
    (await (promise->future (.text response)))))
  (set! button.textContent (await job)))

(.addEventListener button "click" clicked)
(.appendChild document.body button)
(define (wait-for-result) (await job))
