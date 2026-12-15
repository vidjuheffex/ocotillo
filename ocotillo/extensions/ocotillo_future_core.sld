(define-library (ocotillo future core)
  (export make-pending-future future-wait wrap-future future? future-worker future-lock future-started?
          future-started-set! future-runner)
  (import (scheme base) (only (srfi 18) thread-join!))
  (begin
    (define-record-type <future>
      (make-pending-future worker lock started? wait)
      future?
      (wait future-wait)
      (worker future-worker)
      (lock future-lock)
      (started? future-started? future-started-set!))

    (define (wrap-future worker lock started?)
      (make-pending-future worker lock started?
        (lambda (timeout) (thread-join! worker timeout #f))))

    (define (future-runner thunk)
      ;; The worker returns a procedure for either outcome. Polling can then
      ;; distinguish a pending future from any Scheme value or raised object.
      (lambda ()
        (guard (reason (else (lambda () (raise reason))))
          (call-with-values thunk
            (lambda results (lambda () (apply values results)))))))))
