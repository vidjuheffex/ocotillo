(import (scheme base) (scheme lazy))

;; Exercise both sides of a return point. Mutating visits and the log
;; distinguishes continuing a call from restarting the producer.
(define (check label wrap invoke)
  (let ((saved #f) (visits 0) (log '()))
    (define (grab)
      (set! visits (+ visits 1))
      (call/cc (lambda (k) (set! saved k) 0)))
    (let ((n (+ 10 (invoke (wrap grab)))))
      (set! log (cons n log))
      (cond ((= n 10) (saved 11))
            ((= n 21) (saved 32))
            ((and (= visits 1) (equal? log '(42 21 10))) #t)
            (else (error "indirect capture" label visits log))))))

(check 'list list (lambda (fs) ((car fs))))
(check 'vector vector (lambda (fs) ((vector-ref fs 0))))
(check 'promise (lambda (f) (delay f)) (lambda (fs) ((force fs))))
(check 'alias list (lambda (fs) (let ((f (car fs))) (f))))
(check 'nested (lambda (f) (vector (list f)))
       (lambda (fs) ((car (vector-ref fs 0)))))
;; Crossing a second higher-order procedure must also restore the dynamic
;; binding and the consumer, without reevaluating the producer's prefix.
(define context (make-parameter 'outside))
(check 'consumer list
       (lambda (fs)
         (parameterize ((context 'inside))
           (call-with-values
             (lambda () (values ((car fs)) (context)))
             (lambda (x where)
               (unless (eq? where 'inside) (error "lost dynamic binding"))
               x)))))
(unless (eq? (context) 'outside) (error "leaked dynamic binding"))
#t
