(import (scheme base) (srfi 64) (srfi 112))
(test-group "Environment inquiry"
  (test-equal "Ocotillo" (implementation-name))
  (test-assert (string? (implementation-version)))
  (for-each (lambda (proc)
              (let ((v (proc))) (test-assert (or (not v) (string? v)))))
            (list cpu-architecture machine-name os-name os-version)))
