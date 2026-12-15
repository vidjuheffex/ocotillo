(define-library (ocotillo future core)
  (export wrap-future future? future-worker future-lock future-started?
          future-started-set! future-runner)
  (import (scheme base))
  (begin
    (define-record-type <future>
      (wrap-future worker lock started?)
      future?
      (worker future-worker)
      (lock future-lock)
      (started? future-started? future-started-set!))

    (define (future-runner thunk)
      ;; The worker returns a procedure for either outcome. Polling can then
      ;; distinguish a pending future from any Scheme value or raised object.
      (lambda ()
        (guard (reason (else (lambda () (raise reason))))
          (call-with-values thunk
            (lambda results (lambda () (apply values results)))))))))
