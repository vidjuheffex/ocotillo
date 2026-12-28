;; Executed by the Python experiment tests after selected compilation.
(import (srfi 64))
(define cps-runner (test-runner-simple))
(test-with-runner cps-runner
  (test-begin "selected procedures called synchronously")
  (test-equal "pure procedure" 42 (pure 41))
  (test-equal "normal synchronous await" 42 (forward (async 40)))
  (test-equal "higher-order callback" '(42 43)
    (map-wait (list (async 41) (async 42))))
  (test-equal "multiple values" '(1 2) (multi (async (values 1 2))))
  (test-end "selected procedures called synchronously"))
(define cps-failures (test-runner-fail-count cps-runner))
(define cps-passes (test-runner-pass-count cps-runner))
