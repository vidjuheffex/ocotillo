(import (scheme base) (srfi 64) (srfi 128))

;; This explicit final-spec import list makes missing public bindings fail at
;; import time.
(import (only (srfi 128)
              comparator? comparator-ordered? comparator-hashable?
              make-comparator
              make-pair-comparator make-list-comparator make-vector-comparator
              make-eq-comparator make-eqv-comparator make-equal-comparator
              boolean-hash char-hash char-ci-hash
              string-hash string-ci-hash symbol-hash number-hash
              make-default-comparator default-hash comparator-register-default!
              comparator-type-test-predicate comparator-equality-predicate
              comparator-ordering-predicate comparator-hash-function
              comparator-test-type comparator-check-type comparator-hash
              hash-bound hash-salt
              =? <? >? <=? >=?
              comparator-if<=>))
(test-equal "final-spec hash-bound macro is available" 33554432 (hash-bound))
(test-equal "final-spec hash-salt macro is available" #t (integer? (hash-salt)))
(test-equal "final-spec arithmetic comparator macro is available" 'equal
  (comparator-if<=> (make-default-comparator) 5 5 'less 'equal 'greater))
(test-equal "final-spec comparator export resolves" #t (procedure? make-comparator))
(test-equal "final-spec predicate export resolves" #t (procedure? =?))

(define-record-type <test-srfi128-token>
  (make-test-srfi128-token rank)
  test-srfi128-token?
  (rank test-srfi128-token-rank))

(test-group "SRFI 128 comparators"
  (let* ((cmp (make-comparator real? = < number-hash))
         (lists (make-list-comparator cmp list? null? car cdr)))
    (test-equal "list comparator ordering" #t (<? cmp 1 2 3))
    (test-equal "list comparator ordering" #f (<? lists '(1 2) '(1 2)))
    (test-equal "list comparator equality" #t (=? lists '(1 2) '(1 2))))

  (let ((cmp (make-comparator integer? = < #f)))
    (test-equal "comparator predicate" #t (comparator? cmp))
    (test-equal "ordered flag" #t (comparator-ordered? cmp))
    (test-equal "not hashable flag" #f (comparator-hashable? cmp))
    (test-equal "hashable comparator flag" #t (comparator-hashable? (make-equal-comparator)))
    (test-equal "unordered flag" #f
      (comparator-ordered? (make-comparator integer? = #f number-hash)))
    (test-equal "type test invoker accepts" #t (comparator-test-type cmp 7))
    (test-equal "type test invoker rejects" #f (comparator-test-type cmp 7.5))
    (test-equal "check-type invoker returns true" #t (comparator-check-type cmp 7))
    (test-error "check-type invoker rejects wrong type" #t (comparator-check-type cmp 7.5))
    (test-equal "equality accessor invoker" #t
      ((comparator-equality-predicate cmp) 4 4))
    (test-equal "ordering accessor invoker" #t
      ((comparator-ordering-predicate cmp) 3 4))
    (test-equal "equality accessor default invoker" #t
      ((comparator-equality-predicate
        (make-comparator integer? #t
          (lambda (a b) (cond ((< a b) -1) ((> a b) 1) (else 0)))
          number-hash)) 4 4))
    (test-equal "hash accessor invoker" 12
      ((comparator-hash-function (make-comparator integer? = < (lambda (x) (+ x 5)))) 7))
    (test-equal "comparator-hash invoker" 12
      (comparator-hash (make-comparator integer? = < (lambda (x) (+ x 5))) 7))
    (test-error "missing ordering reports an error" #t
      (<? (make-comparator integer? = #f #f) 3 4))
    (test-error "missing hash reports an error" #t (comparator-hash cmp 3)))

  (let ((default (make-default-comparator)))
    (test-equal "comparison predicates chain adjacent arguments" #t (<? default 1 2 3 4))
    (test-equal "comparison predicate chain fails at later pair" #f (<? default 1 3 2))
    (test-equal "equality predicate chains adjacent arguments" #t (=? default 2 2 2))
    (test-equal "greater-than predicate chains adjacent arguments" #t (>? default 4 3 2))
    (test-equal "less-or-equal predicate chains adjacent arguments" #t (<=? default 2 2 3))
    (test-equal "greater-or-equal predicate chains adjacent arguments" #t (>=? default 3 2 2))
    (test-equal "boolean ordering distinguishes false and true" #t (<? default #f #t))
    (test-equal "boolean and number are not equal" #f (=? default #t 1))
    (test-equal "built-in type ordering places booleans before numbers" #t (<? default #t 0))
    (test-equal "built-in type ordering places strings before symbols" #t
      (<? default "a" 'a)))

  (let ((calls 0))
    (test-equal "implicit comparator" 'greater
      (comparator-if<=> (begin (set! calls (+ calls 1)) 2) 1 'less 'equal 'greater))
    (test-equal "evaluate each expression once" 1 calls))

  (let ((default (make-default-comparator)))
    (test-equal "numeric equality includes exact/inexact equivalent values" #t
      (=? default 1 1.0))
    (test-equal "exact/inexact equal numeric values hash alike"
      (default-hash 1) (default-hash 1.0))
    (test-equal "positive and negative zero compare equal" #t (=? default 0.0 -0.0))
    (test-equal "positive and negative zero hash alike"
      (default-hash 0.0) (default-hash -0.0))
    (test-equal "equal rational and binary float hash alike"
      (number-hash 3/8) (number-hash 0.375))
    (test-equal "equal exact and inexact complexes hash alike"
      (number-hash 3/8+1/2i) (number-hash 0.375+0.5i))
    (test-equal "default numerical hash delegates to number-hash"
      (number-hash 123/257) (default-hash 123/257))
    (test-assert "full numeric hashes are exact nonnegative"
      (let ((h (number-hash (/ (expt 2 1000) 7))))
        (and (exact-integer? h) (>= h 0))))
    (test-assert "nearby fractions no longer collapse to a rounded integer"
      (not (= (number-hash 1/1024) (number-hash 2/1024))))
    (test-equal "hash salt is stable in one process" (hash-salt) (hash-salt))
    (test-equal "equal strings hash alike"
      (default-hash (string-copy "same")) (default-hash "same"))
    (test-equal "equal lists hash alike"
      (default-hash (list 1 "two")) (default-hash (list 1 "two")))
    (test-equal "equal vectors hash alike"
      (default-hash (vector 1 "two")) (default-hash (vector 1 "two"))))

  (let* ((default (make-default-comparator))
         (pairs (make-pair-comparator default default))
         (vectors (make-vector-comparator default vector? vector-length vector-ref))
         (nested (cons (vector 1 "two") (list 3 4))))
    (test-equal "default pair fold preserves SRFI 128 hash"
      (comparator-hash pairs nested) (default-hash nested))
    (test-equal "default vector fold preserves SRFI 128 hash"
      (comparator-hash vectors (vector nested "abc"))
      (default-hash (vector nested "abc")))
    (let ((shared (list 'a 'b)))
      (test-equal "sharing is not part of the structural hash"
        (default-hash (vector shared shared))
        (default-hash (vector (list 'a 'b) (list 'a 'b))))))
  (let ((key (list 'before))
        (cmp (make-eq-comparator))
        (cmpv (make-eqv-comparator)))
    (let ((h (comparator-hash cmp key)) (hv (comparator-hash cmpv key)))
      (set-car! key 'after)
      (set-cdr! key key)
      (test-equal "eq comparator hashes identity, even after mutation"
        h (comparator-hash cmp key))
      (test-equal "eqv comparator hashes identity, even after mutation"
        hv (comparator-hash cmpv key))))
  (test-equal (string-hash "A") (default-hash "A"))
  (test-equal (char-ci-hash #\a) (char-ci-hash #\A))

  (let* ((tokens (make-comparator
                  test-srfi128-token?
                  (lambda (a b) (= (test-srfi128-token-rank a)
                                   (test-srfi128-token-rank b)))
                  (lambda (a b) (< (test-srfi128-token-rank a)
                                   (test-srfi128-token-rank b)))
                  test-srfi128-token-rank))
         (first (make-test-srfi128-token 1))
         (second (make-test-srfi128-token 2)))
    (comparator-register-default! tokens)
    (let ((default (make-default-comparator)))
      (test-equal "registered comparator used for default equality" #t (=? default first first))
      (test-equal "registered comparator used for default ordering" #t (<? default first second))
      (test-equal "registered comparator used for default hashing"
        (test-srfi128-token-rank first) (default-hash first)))))
