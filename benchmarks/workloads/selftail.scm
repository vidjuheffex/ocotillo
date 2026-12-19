;; Summing 300,000 integers with an ordinary procedure's self tail call.
(define (sum-to n i total)
  (if (= i n)
      total
      (sum-to n (+ i 1) (+ total i))))

(define (run) (sum-to 300000 0 0))
