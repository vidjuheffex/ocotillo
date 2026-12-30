(import (scheme base) (ocotillo javascript))

(define document (js-global "document"))
(define button (.getElementById document "counter"))
(define count 0)

(.addEventListener button "click"
  (lambda (event)
    (set! count (+ count 1))
    (set! button.textContent (number->string count))))
