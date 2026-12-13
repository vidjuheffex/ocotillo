;; Adapt Chicken's test interface to SRFI 64. The upstream fixture is
;; preserved separately, byte-for-byte. Use SRFI 128 comparators directly.
(import (scheme base) (scheme char) (scheme write) (scheme process-context)
        (srfi 64) (srfi 113) (srfi 128))
(define runner (test-runner-simple))
(test-runner-current! runner)
(define current-test-comparator equal?)
(define (check-expected expected actual)
  (if (current-test-comparator expected actual)
      #t
      (begin
        (display "Expected: ") (write expected) (newline)
        (display "Actual:   ") (write actual) (newline)
        #f)))
(define-syntax test
  (syntax-rules ()
    ((_ expected actual) (test-assert (check-expected expected actual)))
    ((_ name expected actual) (test-assert name (check-expected expected actual)))))
(define (test-exit) (exit (test-exit-code runner)))
(define number-comparator (make-comparator number? = #f number-hash))
(define char-comparator (make-comparator char? char=? char<? char-hash))
(define string-comparator (make-comparator string? string=? string<? string-hash))
(define string-ci-comparator
  (make-comparator string? string-ci=? string-ci<? string-ci-hash))
(define eq-comparator (make-eq-comparator))
(define eqv-comparator (make-eqv-comparator))
(define equal-comparator (make-equal-comparator))
