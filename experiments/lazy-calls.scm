;; The branch can suspend, but the timed inputs always return synchronously.
;; Every iteration crosses two non-tail Scheme call sites with live operands.
(define (step n job)
  (if (< n 0) (await job) n))

(define (next n job)
  (+ 1 (step n job)))

(define (run)
  (let loop ((i 0) (sum 0))
    (if (= i 20000)
        sum
        (loop (+ 1 i) (+ sum (next i #f))))))
