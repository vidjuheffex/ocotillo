;; Squaring and summing 10,000 elements with literal map and for-each callbacks.
(define numbers
  (let loop ((n 10000) (items '()))
    (if (= n 0) items (loop (- n 1) (cons n items)))))

(define (run)
  (let ((total 0)
        (squares (map (lambda (x) (* x x)) numbers)))
    (for-each (lambda (x) (set! total (+ total x))) squares)
    total))
