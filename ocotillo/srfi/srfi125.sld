;;> Comparator-based hash tables with immutable construction and copies,
;;> using shared Scheme hash-table storage and SRFI 128 comparators.
;;> SRFI 69 and SRFI 125 operate on the same tables, with their own
;;> reflection, copy and merge semantics. The comparator's key domain
;;> and immutability are enforced through both APIs.
;;> Capacity and other implementation-dependent hints are ignored; requests
;;> for weak, ephemeral or thread-safe tables signal an error. Keys must
;;> retain their hash and equality while stored, except identity-hashed keys.
(define-library (srfi 125)
  (export make-hash-table
          hash-table
          hash-table-unfold
          alist->hash-table
          hash-table?
          hash-table-contains?
          hash-table-empty?
          hash-table=?
          hash-table-mutable?
          hash-table-ref
          hash-table-ref/default
          hash-table-set!
          hash-table-delete!
          hash-table-intern!
          hash-table-update!
          hash-table-update!/default
          hash-table-pop!
          hash-table-clear!
          hash-table-size
          hash-table-keys
          hash-table-values
          hash-table-entries
          hash-table-find
          hash-table-count
          hash-table-map
          hash-table-for-each
          hash-table-map!
          hash-table-map->list
          hash-table-fold
          hash-table-prune!
          hash-table-copy
          hash-table-empty-copy
          hash-table->alist
          hash-table-union!
          hash-table-intersection!
          hash-table-difference!
          hash-table-xor!
          hash
          string-hash
          string-ci-hash
          hash-by-identity
          hash-table-equivalence-function
          hash-table-hash-function
          hash-table-exists?
          hash-table-walk
          hash-table-merge!)
  (import (scheme base)
          (scheme char)
          (prefix (srfi 128) cmp-)
          (prefix ocotillo.runtime.srfi125_runtime rt-))
  (begin
    ;;> Create a mutable table from a hashable comparator or the legacy
    ;;> equality predicate and optional hash procedure. The type test is
    ;;> retained for all keys. eq? and eqv? use stable implementation hashes.
    (define (make-hash-table comparator/equality . options)
      (cond
        ((cmp-comparator? comparator/equality)
         (unless (cmp-comparator-hashable? comparator/equality)
           (error "make-hash-table requires a hashable comparator"))
         (apply rt-make-table
                (cmp-comparator-type-test-predicate comparator/equality)
                (cmp-comparator-equality-predicate comparator/equality)
                (cmp-comparator-hash-function comparator/equality)
                options))
        ((procedure? comparator/equality)
         (let* ((explicit? (and (pair? options) (procedure? (car options))))
                (hash-function
                  (if explicit? (car options)
                      (cond ((or (eq? comparator/equality eq?)
                                 (eq? comparator/equality eqv?)
                                 (eq? comparator/equality equal?))
                             cmp-default-hash)
                            ((eq? comparator/equality string=?) cmp-string-hash)
                            ((eq? comparator/equality string-ci=?) cmp-string-ci-hash)
                            ((eq? comparator/equality symbol=?) cmp-symbol-hash)
                            (else (error "cannot infer hash function" comparator/equality))))))
           (apply rt-make-table (lambda (key) #t) comparator/equality
                  hash-function (if explicit? (cdr options) options))))
        (else (error "make-hash-table requires a comparator or equality predicate"))))

    ;;> Construct an immutable table from unique alternating key/value pairs.
    (define (hash-table comparator . entries)
      (unless (cmp-comparator? comparator) (error "hash-table requires a comparator"))
      (apply rt-initialize-unique (make-hash-table comparator) entries))

    (define (hash-table-unfold stop? mapper successor seed comparator . options)
      (let ((table (apply make-hash-table comparator options)))
        (let loop ((state seed))
          (if (stop? state) table
              (begin
                (call-with-values (lambda () (mapper state))
                  (lambda (key value) (rt-hash-table-set-bang table key value)))
                (loop (successor state)))))))

    (define (alist->hash-table alist comparator . options)
      (let ((table (apply make-hash-table comparator options)))
        (for-each (lambda (entry)
                    (unless (rt-hash-table-contains-q table (car entry))
                      (rt-hash-table-set-bang table (car entry) (cdr entry))))
                  alist)
        table))

    (define (hash-table=? value-comparator first second)
      (rt-table-equal (cmp-comparator-equality-predicate value-comparator) first second))

    (define (hash-table-map proc comparator table)
      (unless (cmp-comparator? comparator) (error "hash-table-map requires a comparator"))
      (rt-map-to proc (make-hash-table comparator) table))

    (define hash-table? rt-hash-table-q)
    (define hash-table-contains? rt-hash-table-contains-q)
    (define hash-table-empty? rt-hash-table-empty-q)
    (define hash-table-mutable? rt-hash-table-mutable-q)
    (define hash-table-ref rt-hash-table-ref)
    (define hash-table-ref/default rt-hash-table-ref-default)
    (define hash-table-set! rt-hash-table-set-bang)
    (define hash-table-delete! rt-hash-table-delete-bang)
    (define hash-table-intern! rt-hash-table-intern-bang)
    (define hash-table-update! rt-hash-table-update-bang)
    (define hash-table-update!/default rt-hash-table-update-bang-default)
    (define hash-table-pop! rt-hash-table-pop-bang)
    (define hash-table-clear! rt-hash-table-clear-bang)
    (define hash-table-size rt-hash-table-size)
    (define hash-table-keys rt-hash-table-keys)
    (define hash-table-values rt-hash-table-values)
    (define hash-table-entries rt-hash-table-entries)
    (define hash-table-find rt-hash-table-find)
    (define hash-table-count rt-hash-table-count)
    (define hash-table-for-each rt-hash-table-for-each)
    (define hash-table-map! rt-hash-table-map-bang)
    (define hash-table-map->list rt-hash-table-map-to-list)
    (define hash-table-fold rt-hash-table-fold)
    (define hash-table-prune! rt-hash-table-prune-bang)
    (define hash-table-copy rt-hash-table-copy)
    (define hash-table-empty-copy rt-hash-table-empty-copy)
    (define hash-table->alist rt-hash-table-to-alist)
    (define hash-table-union! rt-hash-table-union-bang)
    (define hash-table-intersection! rt-hash-table-intersection-bang)
    (define hash-table-difference! rt-hash-table-difference-bang)
    (define hash-table-xor! rt-hash-table-xor-bang)
    (define hash-table-equivalence-function rt-hash-table-equivalence-function)
    (define hash-table-hash-function rt-hash-table-hash-function)
    (define hash-table-walk rt-hash-table-walk)

    ;; Deprecated SRFI 69 names and signatures. The optional bound on
    ;; these hash functions is accepted and ignored as specified by SRFI 125.
    (define hash-table-exists? hash-table-contains?)
    (define hash-table-merge! hash-table-union!)
    (define (hash obj . ignored) (cmp-default-hash obj))
    (define (string-hash obj . ignored) (cmp-string-hash obj))
    (define (string-ci-hash obj . ignored) (cmp-string-ci-hash obj))
    (define (hash-by-identity obj . ignored) (cmp-default-hash obj))))
