;; Runner state and reporting for (srfi 64).
;; The record separates user callbacks from mutable test/group state.
(define-record-type <test-runner>
  (make-runner pass fail xpass xfail skip groups skips xfails selection results aux automatic finished on-test-begin on-test-end on-group-begin on-group-end on-bad-count on-bad-end-name on-final)
  test-runner?
  (pass test-runner-pass-count test-runner-pass-count!)
  (fail test-runner-fail-count test-runner-fail-count!)
  (xpass test-runner-xpass-count test-runner-xpass-count!)
  (xfail test-runner-xfail-count test-runner-xfail-count!)
  (skip test-runner-skip-count test-runner-skip-count!)
  (groups runner-groups runner-groups!)
  (skips runner-skips runner-skips!)
  (xfails runner-xfails runner-xfails!)
  (selection runner-selection runner-selection!)
  (results test-result-alist test-result-alist!)
  (aux test-runner-aux-value test-runner-aux-value!)
  (automatic runner-automatic? runner-automatic!)
  (finished runner-finished? runner-finished!)
  (on-test-begin test-runner-on-test-begin test-runner-on-test-begin!)
  (on-test-end test-runner-on-test-end test-runner-on-test-end!)
  (on-group-begin test-runner-on-group-begin test-runner-on-group-begin!)
  (on-group-end test-runner-on-group-end test-runner-on-group-end!)
  (on-bad-count test-runner-on-bad-count test-runner-on-bad-count!)
  (on-bad-end-name test-runner-on-bad-end-name test-runner-on-bad-end-name!)
  (on-final test-runner-on-final test-runner-on-final!))

(define-record-type <test-group-state>
  (make-group name expected count skips xfails)
  group-state?
  (name group-name)
  (expected group-expected)
  (count group-count group-count!)
  (skips group-skips)
  (xfails group-xfails))

(define (noop . args) #f)

;; The R7RS parameter holds a mutable cell because the SRFI allows setting
;; the current runner as well as dynamically binding it. Each with-runner
;; scope gets a fresh cell; callers can change selection inside that scope.
(define current-cell (make-parameter (vector #f)))
(define last-cell (make-parameter (vector #f)))
(define factory-cell (make-parameter (vector #f)))

;;> Returns the current runner or #f; with an argument sets the selection.
(define (test-runner-current . maybe-runner)
  (if (null? maybe-runner)
      (vector-ref (current-cell) 0)
      (let ((runner (car maybe-runner)))
        (unless (or (eq? runner #f) (test-runner? runner))
          (error "invalid test runner" runner))
        (vector-set! (current-cell) 0 runner))))

;;> Compatibility setter, equivalent to (test-runner-current runner).
(define (test-runner-current! runner)
  (test-runner-current runner)
  runner)

(define (test-runner-get)
  (or (test-runner-current) (error "no current test runner; use test-begin")))

;;> Creates an independent runner with silent callbacks.
(define (test-runner-null)
  (make-runner 0 0 0 0 0 '() '() '() #t '() #f #f #f noop noop noop noop noop noop noop))

;;> Resets counts, selectors, groups and result properties, retaining callbacks
;;> and the auxiliary value.
(define (test-runner-reset runner)
  (test-runner-pass-count! runner 0)
  (test-runner-fail-count! runner 0)
  (test-runner-xpass-count! runner 0)
  (test-runner-xfail-count! runner 0)
  (test-runner-skip-count! runner 0)
  (runner-groups! runner '())
  (runner-skips! runner '())
  (runner-xfails! runner '())
  (runner-selection! runner #t)
  (test-result-alist! runner '())
  (runner-automatic! runner #f)
  (runner-finished! runner #f)
  #f)

(define (test-runner-simple)
  (let ((runner (test-runner-null)))
    (test-runner-on-test-begin! runner test-on-test-begin-simple)
    (test-runner-on-test-end! runner test-on-test-end-simple)
    (test-runner-on-group-begin! runner test-on-group-begin-simple)
    (test-runner-on-group-end! runner test-on-group-end-simple)
    (test-runner-on-bad-count! runner test-on-bad-count-simple)
    (test-runner-on-bad-end-name! runner test-on-bad-end-name-simple)
    (test-runner-on-final! runner test-on-final-simple)
    runner))

(define (test-runner-factory . maybe-factory)
  (if (null? maybe-factory)
      (or (vector-ref (factory-cell) 0) test-runner-simple)
      (let ((factory (car maybe-factory)))
        (unless (procedure? factory) (error "invalid test runner factory" factory))
        (vector-set! (factory-cell) 0 factory))))

(define (test-runner-create)
  (let ((runner ((test-runner-factory))))
    (unless (test-runner? runner) (error "factory did not return a test runner" runner))
    runner))

(define (call-with-runner runner thunk)
  (unless (test-runner? runner) (error "invalid test runner" runner))
  (parameterize ((current-cell (vector runner)) (last-cell (vector #f)))
    (thunk)))

(define-syntax test-with-runner
  (syntax-rules ()
    ((_ runner body ...)
     (call-with-runner runner (lambda () body ...)))))

(define (test-runner-group-stack runner)
  (map group-name (runner-groups runner)))

(define (test-runner-group-path runner)
  (reverse (test-runner-group-stack runner)))

(define (test-runner-test-name runner)
  (test-result-ref runner 'test-name ""))

;; Result alists belong to a single test. Replacing the list preserves
;; previously archived results when a new test begins.
(define (test-result-ref runner key . maybe-default)
  (let ((entry (assq key (test-result-alist runner))))
    (if entry (cdr entry)
        (if (null? maybe-default) #f (car maybe-default)))))

(define (test-result-remove runner key)
  (let loop ((entries (test-result-alist runner)) (kept '()))
    (if (null? entries)
        (test-result-alist! runner (reverse kept))
        (loop (cdr entries)
              (if (eq? key (caar entries)) kept (cons (car entries) kept))))))

(define (test-result-set! runner key value)
  (test-result-remove runner key)
  (test-result-alist! runner (cons (cons key value) (test-result-alist runner))))

(define (test-result-clear runner)
  (test-result-alist! runner '()))

;;> The most recent outcome is a symbol: pass, fail, skip, xfail or xpass.
(define (test-result-kind . maybe-runner)
  (let ((runner (if (null? maybe-runner) (test-runner-current) (car maybe-runner))))
    (and runner (test-result-ref runner 'result-kind))))

(define (test-passed? . maybe-runner)
  (let ((kind (apply test-result-kind maybe-runner)))
    (or (eq? kind 'pass) (eq? kind 'xpass))))

;; Test selectors. Normalize count/name shorthand once, not on each test.
(define (test-match-name name)
  (lambda (runner) (equal? name (test-runner-test-name runner))))

(define (test-match-nth n . maybe-count)
  (let ((i 0) (count (if (null? maybe-count) 1 (car maybe-count))))
    (unless (and (exact-integer? n) (> n 0) (exact-integer? count) (>= count 0))
      (error "invalid test-match-nth range" n count))
    (lambda (runner)
      (set! i (+ i 1))
      (and (>= i n) (< i (+ n count))))))

(define (as-selector specifier)
  (cond ((procedure? specifier) specifier)
        ((exact-integer? specifier) (test-match-nth 1 specifier))
        ((string? specifier) (test-match-name specifier))
        (else (error "invalid test specifier" specifier))))

;; Every predicate runs even if the result is already known.
(define (selectors-match runner predicates all?)
  (let loop ((rest predicates) (matched all?))
    (if (null? rest)
        matched
        (let ((next (if ((car rest) runner) #t #f)))
          (loop (cdr rest)
                (if all? (and matched next) (or matched next)))))))

(define (test-match-any . specifiers)
  (let ((predicates (map as-selector specifiers)))
    (lambda (runner) (selectors-match runner predicates #f))))

(define (test-match-all . specifiers)
  (let ((predicates (map as-selector specifiers)))
    (lambda (runner) (selectors-match runner predicates #t))))

(define (test-skip . specifiers)
  (let ((runner (test-runner-get)))
    (runner-skips! runner
      (append (runner-skips runner) (list (apply test-match-all specifiers))))))

(define (test-expect-fail . specifiers)
  (let ((runner (test-runner-get)))
    (runner-xfails! runner
      (append (runner-xfails runner) (list (apply test-match-all specifiers))))))

(define (choose-result-kind runner)
  (let* ((selection (runner-selection runner))
         (selected? (or (eq? selection #t) (selectors-match runner selection #f)))
         (skipped? (selectors-match runner (runner-skips runner) #f)))
    (cond ((or (not selected?) skipped?) 'skip)
          ((selectors-match runner (runner-xfails runner) #f) 'xfail)
          (else #f))))

(define (test-apply first . rest)
  (let* ((explicit? (test-runner? first))
         (args (if explicit? rest (cons first rest)))
         (current (test-runner-current))
         (automatic? (and (not explicit?) (not current)))
         (runner (if explicit? first (or current (test-runner-create)))))
    (when (null? args) (error "test-apply requires a procedure"))
    (let* ((backwards (reverse args))
           (thunk (car backwards))
           (specifiers (reverse (cdr backwards)))
           (saved (runner-selection runner))
           (selected (if (null? specifiers) saved (map as-selector specifiers))))
      (unless (procedure? thunk) (error "test-apply requires a procedure" thunk))
      (call-with-runner runner
        (lambda ()
          (dynamic-wind
            (lambda () (runner-selection! runner selected))
            thunk
            (lambda ()
              (runner-selection! runner saved)
              (when (and automatic? (not (runner-finished? runner)))
                (finish-runner runner)))))))))

(define (count-child! runner)
  (unless (null? (runner-groups runner))
    (let ((group (car (runner-groups runner))))
      (group-count! group (+ 1 (group-count group))))))

(define (start-result! runner name source)
  (runner-finished! runner #f)
  (test-result-clear runner)
  (test-result-set! runner 'test-name (if name name ""))
  (when source (test-result-set! runner 'source-form source)))

(define (report-result! runner kind)
  (test-result-set! runner 'result-kind kind)
  (case kind
    ((pass) (test-runner-pass-count! runner (+ 1 (test-runner-pass-count runner))))
    ((fail) (test-runner-fail-count! runner (+ 1 (test-runner-fail-count runner))))
    ((xpass) (test-runner-xpass-count! runner (+ 1 (test-runner-xpass-count runner))))
    ((xfail) (test-runner-xfail-count! runner (+ 1 (test-runner-xfail-count runner))))
    ((skip) (test-runner-skip-count! runner (+ 1 (test-runner-skip-count runner))))
    (else (error "unknown result kind" kind)))
  ((test-runner-on-test-end runner) runner)
  (test-passed? runner))

(define (finish-runner runner)
  (runner-finished! runner #t)
  (vector-set! (last-cell) 0 runner)
  (dynamic-wind
    noop
    (lambda () ((test-runner-on-final runner) runner))
    (lambda ()
      (when (and (runner-automatic? runner) (eq? runner (test-runner-current)))
        (runner-automatic! runner #f)
        (test-runner-current #f)))))

(define (ensure-runner)
  (or (test-runner-current)
      (let ((runner (test-runner-create)))
        (runner-automatic! runner #t)
        (test-runner-current runner)
        runner)))

(define (test-begin name . maybe-count)
  (let ((expected (if (null? maybe-count) #f (car maybe-count))))
    (unless (and (string? name)
                 (or (eq? expected #f) (and (exact-integer? expected) (>= expected 0))))
      (error "invalid test group name or count" name expected))
    (let ((runner (ensure-runner)))
      (count-child! runner)
      (start-result! runner name #f)
      (runner-groups! runner
        (cons (make-group name expected 0 (runner-skips runner) (runner-xfails runner))
              (runner-groups runner)))
      ((test-runner-on-group-begin runner) runner name expected)
      #f)))

(define (test-end . maybe-name)
  (let* ((runner (test-runner-get)) (groups (runner-groups runner)))
    (when (null? groups) (error "test-end without test-begin"))
    (let* ((group (car groups))
           (name (group-name group))
           (expected (group-expected group)))
      (start-result! runner name #f)
      (when (and (pair? maybe-name) (not (equal? (car maybe-name) name)))
        ((test-runner-on-bad-end-name runner) runner name (car maybe-name)))
      (when (and expected (not (= (group-count group) expected)))
        ((test-runner-on-bad-count runner) runner (group-count group) expected))
      ((test-runner-on-group-end runner) runner)
      (runner-groups! runner (cdr groups))
      (runner-skips! runner (group-skips group))
      (runner-xfails! runner (group-xfails group))
      (when (null? (runner-groups runner)) (finish-runner runner))
      #f)))

(define (call-with-test-group name thunk)
  (let ((runner (ensure-runner)))
    (start-result! runner name #f)
    (let ((kind (choose-result-kind runner)))
      (if (eq? kind 'skip)
          (begin
            (count-child! runner)
            (test-result-set! runner 'result-kind 'skip)
            ;; A skipped group is one skipped group, not an individual
            ;; test-case callback. Its body and cleanup are never evaluated.
            (test-runner-skip-count! runner (+ 1 (test-runner-skip-count runner)))
            (when (and (runner-automatic? runner) (null? (runner-groups runner)))
              (finish-runner runner))
            #f)
          (dynamic-wind
            (lambda ()
              (test-begin name)
              (when (eq? kind 'xfail)
                (runner-xfails! runner
                  (append (runner-xfails runner) (list (lambda (r) #t))))))
            thunk
            (lambda () (test-end name)))))))

(define-syntax test-group
  (syntax-rules ()
    ((_ name) (call-with-test-group name (lambda () #f)))
    ((_ name body ...) (call-with-test-group name (lambda () body ...)))))

;; Separate the final cleanup expression from the preceding procedure body,
;; keeping internal definitions in their original lexical scope.
(define-syntax group-cleanup
  (syntax-rules ()
    ((_ name (body ...) cleanup)
     (test-group name (dynamic-wind noop (lambda () body ... #f)
                                    (lambda () cleanup))))
    ((_ name (body ...) next rest ...)
     (group-cleanup name (body ... next) rest ...))))

(define-syntax test-group-with-cleanup
  (syntax-rules ()
    ((_ name body ...)
     (group-cleanup name () body ...))))

;; Simple runner: preserve Ocotillo's existing concise summary and failure
;; format, but write through Scheme's current output port.
(define (test-on-test-begin-simple runner) #f)

(define (test-on-test-end-simple runner)
  (let ((kind (test-result-kind runner)))
    (when (or (eq? kind 'fail) (eq? kind 'xpass))
      (display (if (eq? kind 'xpass) "XPASS " "FAIL "))
      (display (test-runner-test-name runner)) (newline)
      (let ((expected (or (assq 'expected-value (test-result-alist runner))
                          (assq 'expected-error (test-result-alist runner))))
            (actual (or (assq 'actual-error (test-result-alist runner))
                        (assq 'actual-value (test-result-alist runner)))))
        (when expected (display "  expected: ") (write (cdr expected)) (newline))
        (when actual (display "  actual:   ") (write (cdr actual)) (newline))))))

(define (test-on-group-begin-simple runner name count)
  (display "%%%% Starting test ") (display name) (newline))

(define (test-on-group-end-simple runner)
  (display "%%%% Finished test ") (display (car (test-runner-group-stack runner))) (newline))

(define (test-on-bad-count-simple runner actual expected)
  (error "test group count mismatch" (test-runner-test-name runner) actual expected))

(define (test-on-bad-end-name-simple runner begin end)
  (error "test-end name does not match test-begin" begin end))

(define (runner-or-last maybe-runner)
  (if (pair? maybe-runner) (car maybe-runner)
      (or (test-runner-current) (vector-ref (last-cell) 0))))

;;> Print the accumulated counts. The optional no-argument form is retained
;;> for Ocotillo callers and uses the current or last completed runner.
(define (test-on-final-simple . maybe-runner)
  (let ((runner (runner-or-last maybe-runner)))
    (unless runner (error "no test runner to report"))
    (display "%%%% Summary: ")
    (display (test-runner-pass-count runner)) (display " passed, ")
    (display (test-runner-fail-count runner)) (display " failed, ")
    (display (test-runner-skip-count runner)) (display " skipped, ")
    (display (test-runner-xfail-count runner)) (display " expected failed, ")
    (display (test-runner-xpass-count runner)) (display " unexpected passed")
    (newline)
    #f))

;;> Ocotillo extension: nonzero for failures or unexpected passes. Without
;;> an explicit runner use the current or last completed runner.
(define (test-exit-code . maybe-runner)
  (let ((runner (runner-or-last maybe-runner)))
    (if (and runner (or (> (test-runner-fail-count runner) 0)
                        (> (test-runner-xpass-count runner) 0)))
        1 0)))
