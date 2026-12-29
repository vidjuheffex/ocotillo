(import (scheme base)
        (ocotillo javascript)
        (rename (ocotillo javascript |./ffi-host.mjs|) (namespace host)))

(define counter (make-object host.Counter 40))
(define (callback x)
  (call/cc (lambda (k) (k (+ x 1)))))
(.invoke host callback (.add counter 1))
