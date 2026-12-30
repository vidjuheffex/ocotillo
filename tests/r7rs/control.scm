(import (scheme base))

;; No implementation-specific assertions, macros, or test runner.
(define (check label expected actual)
  (unless (equal? expected actual) (error "control" label expected actual)))

(define (revisit)
  (let ((saved #f) (log '()) (p (make-parameter 'outside)))
    (define (record x) (set! log (cons x log)))
    (let ((answer
           (parameterize ((p 'inside))
             (dynamic-wind
               (lambda () (record (p)))
               (lambda () (call/cc (lambda (k) (set! saved k) 0)))
               (lambda () (record 'exit))))))
      (record answer)
      (record (p))
      (if (< answer 2) (saved (+ answer 1)) (reverse log)))))

(check 'wind '(inside exit 0 outside inside exit 1 outside inside exit 2 outside)
       (revisit))
(check 'empty-values 42 (call-with-values (lambda () (values)) (lambda () 42)))
(check 'handler 42
       (with-exception-handler (lambda (x) (+ x 1))
         (lambda () (+ 1 (raise-continuable 40)))))
(check 'guard 42 (guard (x ((number? x) (+ x 1))) (raise 41)))
(check 'recipient 42
       (let loop ((n 5000))
         (cond ((zero? n) 42)
               ((- n 1) => (lambda (i) (apply loop (list i)))))))
(check 'port '(20 22)
       (call-with-values
         (lambda ()
           (call-with-port (open-input-string "")
             (lambda (port) (values 20 22))))
         list))
#t
