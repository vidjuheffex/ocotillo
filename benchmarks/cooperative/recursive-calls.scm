;; Mutual non-tail calls with a cold suspension branch. A negative input
;; also exercises the same helpers with a pending SRFI future in the tests.
(define (left n job)
  (if (< n 0) (await job)
      (if (= n 0) 0 (+ n (right (- n 1) job)))))
(define (right n job)
  (if (< n 0) (await job)
      (if (= n 0) 0 (+ n (left (- n 1) job)))))
(define (run)
  (let loop ((i 0) (sum 0))
    (if (= i 5000) sum
        (loop (+ i 1) (+ sum (left 12 #f))))))
