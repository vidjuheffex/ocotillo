;; Building 40 lists of 500 cells by tail recursion modulo cons.
(define (range-list from to)
  (if (= from to)
      '()
      (cons from (range-list (+ from 1) to))))

(define (run)
  (let loop ((i 0) (total 0))
    (if (= i 40)
        total
        (let ((items (range-list i (+ i 500))))
          (loop (+ i 1) (+ total (car items) (cadr items)))))))
