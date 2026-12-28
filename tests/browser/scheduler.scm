(import (scheme base) (srfi 64) (srfi 290) (ocotillo scheduler))

(test-begin "browser scheduler")
(test-eq "JSPI has no desktop scheduler" #f (current-scheduler))
(test-error "desktop binding is unavailable" #t
  (with-scheduler (make-scheduler values values values) (lambda () #f)))
(test-equal "browser tasks still use JSPI" 42 (await (async (+ 1 (await (async 41))))))
(test-end "browser scheduler")
