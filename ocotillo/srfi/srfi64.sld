;;> SRFI 64 test suites, independent runners, dynamic runner selection,
;;> scoped test selectors, result properties and reporting callbacks.
;;> Ocotillo also supports Python exception classes in \code{test-error},
;;> and \code{test-exit-code} returns a process status for the runner.
(define-library (srfi 64)
  (export test-runner-pass-count
          test-runner-pass-count!
          test-runner-fail-count
          test-runner-fail-count!
          test-runner-xpass-count
          test-runner-xpass-count!
          test-runner-xfail-count
          test-runner-xfail-count!
          test-runner-skip-count
          test-runner-skip-count!
          test-result-alist
          test-result-alist!
          test-runner-aux-value
          test-runner-aux-value!
          test-runner-on-test-begin
          test-runner-on-test-begin!
          test-runner-on-test-end
          test-runner-on-test-end!
          test-runner-on-group-begin
          test-runner-on-group-begin!
          test-runner-on-group-end
          test-runner-on-group-end!
          test-runner-on-bad-count
          test-runner-on-bad-count!
          test-runner-on-bad-end-name
          test-runner-on-bad-end-name!
          test-runner-on-final
          test-runner-on-final!
          test-begin
          test-end
          test-skip
          test-expect-fail
          test-runner?
          test-runner-simple
          test-runner-null
          test-runner-current
          test-runner-current!
          test-runner-get
          test-runner-create
          test-runner-factory
          test-runner-reset
          test-runner-group-path
          test-runner-group-stack
          test-runner-test-name
          test-result-ref
          test-result-set!
          test-result-remove
          test-result-clear
          test-result-kind
          test-passed?
          test-match-name
          test-match-nth
          test-match-all
          test-match-any
          test-apply
          test-with-runner
          test-read-eval-string
          test-exit-code
          test-on-test-begin-simple
          test-on-test-end-simple
          test-on-group-begin-simple
          test-on-group-end-simple
          test-on-bad-count-simple
          test-on-bad-end-name-simple
          test-on-final-simple
          test-assert
          test-equal
          test-eqv
          test-eq
          test-approximate
          test-error
          test-group
          test-group-with-cleanup)
  (import (scheme base)
          (scheme read)
          (scheme write)
          (scheme eval)
          ocotillo.lang.dot_syntax)
  (include "srfi64-runner.scm")
  (include "srfi64-cases.scm"))
