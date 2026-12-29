(import (scheme base)
        (ocotillo javascript)
        (rename (ocotillo javascript |./ffi-host.mjs|) (namespace host)))

(define counter (js-new (js-ref host "Counter") (scheme->js 40)))
(define callback
  (js-callback
    (lambda (x)
      (scheme->js
        (call/cc (lambda (k) (k (+ (js->scheme x) 1))))))))
(js->scheme
  (js-invoke host "invoke" callback
    (js-invoke counter "add" (scheme->js 1))))
