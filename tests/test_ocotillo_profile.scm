(import (scheme base) (srfi 64) (ocotillo profile))
(test-begin "ocotillo profile")
(test-equal "nested regions preserve multiple values" '(40 2)
  (call-with-values
    (lambda () (with-profile (lambda () (with-profile (lambda () (values 40 2))))))
    list))
(test-error "propagate errors" #t (with-profile (lambda () (error "stop"))))
(test-equal "usable after an error" 42 (with-profile (lambda () 42)))
(test-end "ocotillo profile")
