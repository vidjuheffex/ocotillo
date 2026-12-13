;; Individual cases, preserving evaluation order and evaluating neither
;; expected values nor test expressions if a selector skips them.
(define (_identity value) value)
(define (same-object? left right) (eq? left right))
(define (same-value? left right) (equal? left right))
(define (same-number-or-object? left right) (eqv? left right))

(define (run-case name source thunk)
  (let ((runner (test-runner-get)))
    (count-child! runner)
    (start-result! runner name source)
    (let ((initial (choose-result-kind runner)))
      (test-result-set! runner 'result-kind initial)
      ((test-runner-on-test-begin runner) runner)
      (let ((kind (test-result-kind runner)))
        (if (eq? kind 'skip)
            (report-result! runner 'skip)
            (let ((passed
                   (guard (raised (else
                                    (test-result-set! runner 'actual-error raised)
                                    #f))
                     (thunk runner))))
              (report-result! runner
                (if (eq? kind 'xfail)
                    (if passed 'xpass 'xfail)
                    (if passed 'pass 'fail)))))))))

(define (test-assert-thunk name thunk source)
  (run-case name source
    (lambda (runner)
      (test-result-set! runner 'expected-value #t)
      (let ((actual (thunk)))
        (test-result-set! runner 'actual-value actual)
        (not (eq? actual #f))))))

(define (test-compare-thunks name expected-thunk actual-thunk comparator source)
  (run-case name source
    (lambda (runner)
      (let ((expected (expected-thunk)))
        (test-result-set! runner 'expected-value expected)
        (let ((actual (actual-thunk)))
          (test-result-set! runner 'actual-value actual)
          (comparator expected actual))))))

(define (test-approximate-thunks name expected-thunk actual-thunk error-thunk source)
  (run-case name source
    (lambda (runner)
      (let* ((expected (expected-thunk))
             (actual (actual-thunk))
             (tolerance (error-thunk)))
        (test-result-set! runner 'expected-value expected)
        (test-result-set! runner 'actual-value actual)
        (and (>= actual (- expected tolerance))
             (<= actual (+ expected tolerance)))))))

(define (error-matches? expected raised)
  (or (eq? expected #t)
      (if (isinstance expected type) (isinstance raised expected)
          (if (procedure? expected) (expected raised) #f))))

(define (test-error-thunk name expected-thunk thunk source)
  (run-case name source
    (lambda (runner)
      (let ((expected (expected-thunk)))
        (test-result-set! runner 'expected-error expected)
        (let ((outcome (guard (raised (else (list 'raised raised)))
                         (list 'returned (thunk)))))
          (if (eq? (car outcome) 'raised)
              (begin
                (test-result-set! runner 'actual-error (cadr outcome))
                (error-matches? expected (cadr outcome)))
              (begin
                (test-result-set! runner 'actual-value (cadr outcome))
                #f)))))))

;; Existing Python harness entry point for compiler-level checks.
(define (record-result name passed expected actual)
  (run-case name #f
    (lambda (runner)
      (test-result-set! runner 'expected-value expected)
      (test-result-set! runner 'actual-value actual)
      passed)))

;;> Read exactly one datum and evaluate it in a fresh (scheme base)
;;> environment. Trailing characters, including whitespace, are errors.
(define (test-read-eval-string text)
  (let* ((port (open-input-string text)) (datum (read port)))
    (when (or (eof-object? datum) (not (eof-object? (read-char port))))
      (error "test-read-eval-string requires exactly one datum"))
    (eval datum (environment '(scheme base)))))

(define-syntax test-assert
  (syntax-rules ()
    ((_ name expression)
     (test-assert-thunk name
                        (lambda () (_identity expression))
                        'expression))
    ((_ expression)
     (test-assert-thunk #f
                        (lambda () (_identity expression))
                        'expression))))

(define-syntax test-equal
  (syntax-rules ()
    ((_ name expected actual)
     (test-compare-thunks name
                          (lambda () (_identity expected))
                          (lambda () (_identity actual))
                          same-value?
                          'actual))
    ((_ expected actual)
     (test-compare-thunks #f
                          (lambda () (_identity expected))
                          (lambda () (_identity actual))
                          same-value?
                          'actual))))

(define-syntax test-eqv
  (syntax-rules ()
    ((_ name expected actual)
     (test-compare-thunks name
                          (lambda () (_identity expected))
                          (lambda () (_identity actual))
                          same-number-or-object?
                          'actual))
    ((_ expected actual)
     (test-compare-thunks #f
                          (lambda () (_identity expected))
                          (lambda () (_identity actual))
                          same-number-or-object?
                          'actual))))

(define-syntax test-eq
  (syntax-rules ()
    ((_ name expected actual)
     (test-compare-thunks name
                          (lambda () (_identity expected))
                          (lambda () (_identity actual))
                          same-object?
                          'actual))
    ((_ expected actual)
     (test-compare-thunks #f
                          (lambda () (_identity expected))
                          (lambda () (_identity actual))
                          same-object?
                          'actual))))

(define-syntax test-approximate
  (syntax-rules ()
    ((_ name expected actual tolerance)
     (test-approximate-thunks name
                              (lambda () (_identity expected))
                              (lambda () (_identity actual))
                              (lambda () (_identity tolerance))
                              'actual))
    ((_ expected actual tolerance)
     (test-approximate-thunks #f
                              (lambda () (_identity expected))
                              (lambda () (_identity actual))
                              (lambda () (_identity tolerance))
                              'actual))))

(define-syntax test-error
  (syntax-rules ()
    ((_ name expected-error expression)
     (test-error-thunk name
                       (lambda () (_identity expected-error))
                       (lambda () (_identity expression))
                       'expression))
    ((_ expected-error expression)
     (test-error-thunk #f
                       (lambda () (_identity expected-error))
                       (lambda () (_identity expression))
                       'expression))
    ((_ expression)
     (test-error-thunk #f
                       (lambda () #t)
                       (lambda () (_identity expression))
                       'expression))))
