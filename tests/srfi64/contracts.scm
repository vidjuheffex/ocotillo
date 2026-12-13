;; Additional tests for the final SRFI and Ocotillo's compatibility extensions.
(import (scheme base) (scheme read) (scheme write) (scheme process-context) (srfi 64))

;; Auto-install, teardown, and no-argument exit status.
(define implicit (test-runner-current))
(unless (eq? implicit #f) (error "current runner should initially be absent"))
(test-begin "automatic" 1)
(define automatic (test-runner-current))
(test-assert #t)
(test-end "automatic")
(unless (and (test-runner? automatic) (not (test-runner-current))
             (= 1 (test-runner-pass-count automatic)) (= 0 (test-exit-code)))
  (error "automatic lifecycle"))

(define outer (test-runner-simple))
(test-runner-current outer)
(test-begin "contracts")

(test-error "no runner" #t
  (let ((saved (test-runner-current)))
    (dynamic-wind (lambda () (test-runner-current #f))
                  (lambda () (test-runner-get))
                  (lambda () (test-runner-current saved)))))

(test-assert "independent runner records"
  (let ((a (test-runner-null)) (b (test-runner-null)))
    (test-with-runner a (test-assert #t))
    (test-with-runner b (test-assert #f))
    (and (not (eq? a b)) (= 1 (test-runner-pass-count a))
         (= 0 (test-runner-fail-count a)) (= 1 (test-runner-fail-count b))
         (= 0 (test-runner-pass-count b)) (eq? outer (test-runner-current)))))

(test-assert "factory and explicit setter"
  (let ((saved (test-runner-factory)))
    (dynamic-wind
      (lambda () (test-runner-factory test-runner-null))
      (lambda ()
        (let ((runner (test-runner-create)))
          (and (test-runner? runner)
               (eq? (test-runner-current! runner) runner)
               (eq? runner (test-runner-current)))))
      (lambda () (test-runner-factory saved) (test-runner-current outer)))))

(test-equal "callback timing and group paths"
  '((begin ("outer") "outer" 3)
    (case-begin ("outer") "one" #f)
    (case-end ("outer") "one" pass 1)
    (begin ("outer" "inner") "inner" 2)
    (case-begin ("outer" "inner") "two" #f)
    (case-end ("outer" "inner") "two" pass 2)
    (case-begin ("outer" "inner") "three" #f)
    (case-end ("outer" "inner") "three" pass 3)
    (end ("outer" "inner") "inner")
    (case-begin ("outer") "four" #f)
    (case-end ("outer") "four" pass 4)
    (end ("outer") "outer")
    (final ()))
  (let ((runner (test-runner-null)) (events '()))
    (define (push item) (set! events (cons item events)))
    (test-runner-on-group-begin! runner
      (lambda (r name count) (push (list 'begin (test-runner-group-path r) name count))))
    (test-runner-on-test-begin! runner
      (lambda (r) (push (list 'case-begin (test-runner-group-path r)
                              (test-runner-test-name r) (test-result-kind r)))))
    (test-runner-on-test-end! runner
      (lambda (r) (push (list 'case-end (test-runner-group-path r)
                              (test-runner-test-name r) (test-result-kind r)
                              (test-runner-pass-count r)))))
    (test-runner-on-group-end! runner
      (lambda (r) (push (list 'end (test-runner-group-path r) (test-runner-test-name r)))))
    (test-runner-on-final! runner (lambda (r) (push (list 'final (test-runner-group-path r)))))
    (test-runner-on-bad-count! runner (lambda args (error "wrong count" args)))
    (test-with-runner runner
      (test-begin "outer" 3)
      (test-assert "one" #t)
      (test-begin "inner" 2)
      (test-assert "two" #t)
      (test-assert "three" #t)
      (test-end "inner")
      (test-assert "four" #t)
      (test-end "outer"))
    (reverse events)))

(test-equal "bad count and end-name callback arguments"
  '((name "a" "b") (count 1 2))
  (let ((r (test-runner-null)) (events '()))
    (test-runner-on-bad-count! r (lambda (r actual expected)
      (set! events (cons (list 'count actual expected) events))))
    (test-runner-on-bad-end-name! r (lambda (r begin end)
      (set! events (cons (list 'name begin end) events))))
    (test-with-runner r
      (test-begin "a" 2) (test-assert #t) (test-end "b"))
    (reverse events)))

(test-equal "selectors never evaluate skipped expressions and restore at group end"
  '(1 1 1 1 2 0)
  (let ((r (test-runner-null)) (evaluations 0))
    (test-with-runner r
      (test-begin "nested")
      (test-skip "skip")
      (test-equal "skip" (set! evaluations 100) (set! evaluations 200))
      (test-error "skip" (set! evaluations 300) (set! evaluations 400))
      (test-expect-fail "xfail")
      (test-expect-fail "xpass")
      (test-assert "xfail" #f)
      (test-assert "xpass" #t)
      (test-end "nested")
      (test-assert "skip" (begin (set! evaluations (+ evaluations 1)) #t))
      (test-assert "xfail" #f))
    (list (test-runner-pass-count r) (test-runner-fail-count r)
          (test-runner-xfail-count r) (test-runner-xpass-count r)
          (test-runner-skip-count r) (- evaluations 1))))

(test-equal "skip an entire group without cleanup"
  '(0 1)
  (let ((r (test-runner-null)) (runs 0))
    (test-with-runner r
      (test-begin "outer" 1)
      (test-skip "group")
      (test-group-with-cleanup "group"
        (set! runs (+ runs 1))
        (set! runs (+ runs 1)))
      (test-end "outer"))
    (list runs (test-runner-skip-count r))))

(test-equal "cleanup and selection restored on error"
  '(1 #t #t)
  (let ((r (test-runner-null)) (runs 0))
    (guard (e (else #f))
      (test-apply r "selected"
        (lambda ()
          (test-group-with-cleanup "selected"
            (error "leave")
            (set! runs (+ runs 1))))))
    (test-with-runner r (test-assert "not-selected" #t))
    (list runs (eq? (test-runner-current) outer) (= 1 (test-runner-pass-count r)))))

(test-assert "test-apply with zero specifiers"
  (let ((r (test-runner-null)))
    (test-apply r (lambda () (test-assert #t)))
    (= 1 (test-runner-pass-count r))))

(test-assert "result properties and archive"
  (let ((r (test-runner-null)))
    (test-with-runner r
      (test-equal 1 2)
      (let ((saved (test-result-alist r)))
        (test-result-set! r 'custom 9)
        (test-result-remove r 'custom)
        (let ((default (test-result-ref r 'custom 'missing)))
          (test-assert #t)
          (and (eq? default 'missing)
               (eq? (cdr (assq 'result-kind saved)) 'fail)
               (= 1 (cdr (assq 'expected-value saved)))
               (= 2 (cdr (assq 'actual-value saved)))
               (eq? (test-result-kind r) 'pass)
               (test-passed? r)))))))

(test-assert "reset retains hooks and aux value"
  (let ((r (test-runner-null)) (callback (lambda (r) #f)))
    (test-runner-on-test-end! r callback)
    (test-runner-aux-value! r 'extra)
    (test-with-runner r (test-assert #f))
    (test-runner-reset r)
    (and (zero? (test-runner-fail-count r)) (not (test-result-kind r))
         (null? (test-result-alist r)) (null? (test-runner-group-stack r))
         (eq? callback (test-runner-on-test-end r))
         (eq? 'extra (test-runner-aux-value r)))))

(test-assert "expected expression exceptions fail the test"
  (let ((r (test-runner-null)))
    (test-with-runner r (test-equal (error "expected") #f))
    (and (eq? 'fail (test-result-kind r)) (test-result-ref r 'actual-error))))

(test-assert "Python exception classes"
  (let ((r (test-runner-null)))
    (test-with-runner r (test-error ValueError (raise (ValueError "x"))))
    (and (test-passed? r) (test-result-ref r 'actual-error)
         (eq? ValueError (test-result-ref r 'expected-error)))))

(test-assert "unexpected passes are unsuccessful exit status"
  (let ((r (test-runner-null)))
    (test-with-runner r (test-expect-fail 1) (test-assert #t))
    (= 1 (test-exit-code r))))

(test-equal "read/eval" 7 (test-read-eval-string "(+ 3 4)"))
(test-error "malformed datum" #t (test-read-eval-string "(+ 3"))
(test-error "extra whitespace" #t (test-read-eval-string "(+ 3 4) "))
(test-error "extra datum" #t (test-read-eval-string "1 2"))
(test-end "contracts")
(when (= 0 (test-exit-code outer)) (display "SRFI64-CONTRACTS OK") (newline))
(exit (test-exit-code outer))
