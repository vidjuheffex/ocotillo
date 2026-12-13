;; Shared storage, representative selection and iteration.
;; An association's value is a private (representative . count) pair.
;; Never modify these pairs in place: a table copy can share them safely.
(define-record-type <collection>
  (raw-collection table comparator key-hash multi? readers)
  collection?
  (table collection-table collection-table!)
  (comparator collection-comparator)
  (key-hash collection-key-hash)
  (multi? collection-multi?)
  (readers collection-readers collection-readers!))

(define (set? value)
  (and (collection? value) (not (collection-multi? value))))

(define (bag? value)
  (and (collection? value) (collection-multi? value)))

(define (check-set value)
  (unless (set? value) (error "expected a set" value))
  value)

(define (check-bag value)
  (unless (bag? value) (error "expected a bag" value))
  value)

(define (check-comparator left right)
  (unless (eq? (collection-comparator left) (collection-comparator right))
    (error "different element comparators")))

(define (check-collections check first rest)
  (check first)
  (for-each (lambda (other) (check other) (check-comparator first other)) rest)
  first)

;; SRFI 113 permits requiring hashes, but explicitly exempts these five
;; standard equality predicates. Supply a suitable hash when needed.
(define (element-hash comparator)
  (let ((equal (c:comparator-equality-predicate comparator)))
    (cond ((eq? equal eq?)
           (c:comparator-hash-function (c:make-eq-comparator)))
          ((eq? equal eqv?)
           (c:comparator-hash-function (c:make-eqv-comparator)))
          ((c:comparator-hashable? comparator)
           (c:comparator-hash-function comparator))
          ((eq? equal equal?)
           (c:comparator-hash-function (c:make-equal-comparator)))
          ((eq? equal string=?) c:string-hash)
          ((eq? equal string-ci=?) c:string-ci-hash)
          (else (error "set or bag requires a hashable comparator" comparator)))))

(define (make-collection comparator multi?)
  (unless (c:comparator? comparator) (error "expected a comparator" comparator))
  (let* ((hash (element-hash comparator))
         (storage-comparator
           (c:make-comparator (c:comparator-type-test-predicate comparator)
                              (c:comparator-equality-predicate comparator)
                              #f hash)))
    (raw-collection (h:make-hash-table storage-comparator)
                    comparator hash multi? 0)))

(define (with-collection-read collection thunk)
  (dynamic-wind
    (lambda () (collection-readers! collection (+ 1 (collection-readers collection))))
    thunk
    (lambda () (collection-readers! collection (- (collection-readers collection) 1)))))

(define (require-writable collection)
  (unless (= 0 (collection-readers collection))
    (error "cannot mutate a set or bag during traversal or key comparison")))

(define (collection-copy collection)
  (with-collection-read collection
    (lambda ()
      (raw-collection (h:hash-table-copy (collection-table collection) #t)
                      (collection-comparator collection)
                      (collection-key-hash collection)
                      (collection-multi? collection) 0))))

(define (empty-like collection)
  (raw-collection (h:hash-table-empty-copy (collection-table collection))
                  (collection-comparator collection)
                  (collection-key-hash collection)
                  (collection-multi? collection) 0))

;; The new table is private to a just-computed result. Swap it only when
;; no iteration is active, so aliasing cannot change a source operand
;; during a linear update.
(define (commit-collection! target result)
  (require-writable target)
  (collection-table! target (collection-table result))
  target)

(define (entry collection element)
  (with-collection-read collection
    (lambda ()
      (if (c:comparator-test-type (collection-comparator collection) element)
          (h:hash-table-ref/default (collection-table collection) element #f)
          #f))))

(define (element-count collection element)
  (let ((found (entry collection element)))
    (if found (cdr found) 0)))

(define (collection-member collection element default)
  (let ((found (entry collection element)))
    (if found (car found) default)))

(define (collection-contains? collection element)
  (if (entry collection element) #t #f))

(define (collection-empty? collection)
  (h:hash-table-empty? (collection-table collection)))

(define (collection-unique-size collection)
  (h:hash-table-size (collection-table collection)))

;; All count transitions go through this function. No zero/negative
;; counts ever reside in a live collection, and sets have only count 1.
(define (write-count! collection element count replace?)
  (require-writable collection)
  (with-collection-read collection
    (lambda ()
      (let* ((comparator (collection-comparator collection))
             (table (collection-table collection)))
        (if (<= count 0)
            (when (c:comparator-test-type comparator element)
              (h:hash-table-delete! table element))
            (begin
              (c:comparator-check-type comparator element)
              (let* ((found (h:hash-table-ref/default table element #f))
                     (key (if (and found (not replace?)) (car found) element))
                     (n (if (collection-multi? collection) count 1)))
                (unless (and found (not replace?) (= n (cdr found)))
                  (h:hash-table-set! table key (cons key n)))))))))
  collection)

(define (adjust-count! collection element delta)
  (write-count! collection element (+ (element-count collection element) delta) #f))

(define (adjoin-list! collection elements)
  (require-writable collection)
  (for-each (lambda (element) (adjust-count! collection element 1)) elements)
  collection)

(define (delete-list! collection elements)
  (require-writable collection)
  (for-each (lambda (element) (adjust-count! collection element -1)) elements)
  collection)

(define (replace-element! collection element)
  (require-writable collection)
  (let ((found (entry collection element)))
    (if found (write-count! collection element (cdr found) #t) collection)))

(define (from-list comparator multi? elements)
  (adjoin-list! (make-collection comparator multi?) elements))

(define (unfold-collection comparator stop? mapper successor seed multi?)
  (let ((result (make-collection comparator multi?)))
    (let loop ((state seed))
      (unless (stop? state)
        (adjust-count! result (mapper state) 1)
        (loop (successor state))))
    result))

;; Accept the final SRFI comparator-first form and the reference
;; implementation / recommended SRFI 125-style comparator-last form.
(define (unfold-arguments a b c d e multi?)
  (if (c:comparator? a)
      (unfold-collection a b c d e multi?)
      (unfold-collection e a b c d multi?)))

(define (for-each-unique proc collection)
  (with-collection-read collection
    (lambda ()
      (h:hash-table-for-each
        (lambda (key association) (proc (car association) (cdr association)))
        (collection-table collection)))))

(define (for-each-element proc collection)
  (for-each-unique
    (lambda (element count)
      (let loop ((n count))
        (when (> n 0)
          (proc element)
          (loop (- n 1)))))
    collection))

(define (fold-unique proc seed collection)
  (let ((result seed))
    (for-each-unique
      (lambda (element count) (set! result (proc element count result)))
      collection)
    result))

(define (fold-elements proc seed collection)
  (let ((result seed))
    (for-each-element (lambda (element) (set! result (proc element result))) collection)
    result))

(define (collection-size collection)
  (if (collection-multi? collection)
      (fold-unique (lambda (element count total) (+ total count)) 0 collection)
      (collection-unique-size collection)))

(define (collection->list collection)
  (fold-elements cons '() collection))

(define (collection-find predicate collection failure)
  (call-with-current-continuation
    (lambda (return)
      (for-each-element (lambda (element) (when (predicate element) (return element)))
                        collection)
      (failure))))

(define (collection-count predicate collection)
  (fold-elements (lambda (element total) (if (predicate element) (+ total 1) total))
                 0 collection))

(define (collection-any? predicate collection)
  (call-with-current-continuation
    (lambda (return)
      (for-each-element (lambda (element) (when (predicate element) (return #t)))
                        collection)
      #f)))

(define (collection-every? predicate collection)
  (not (collection-any? (lambda (element) (not (predicate element))) collection)))

;; Search continuations return the updated collection and the caller's
;; value. An update replaces the representative if the new element is
;; equivalent to the old one; otherwise it moves one occurrence.
(define (collection-search! collection element failure success)
  (require-writable collection)
  (let ((found (entry collection element)))
    (if found
        (success
          (car found)
          (lambda (new-element object)
            (c:comparator-check-type (collection-comparator collection) new-element)
            (let ((new-entry (entry collection new-element)))
              (if (eq? found new-entry)
                  (write-count! collection new-element (cdr found) #t)
                  (begin
                    (adjust-count! collection element -1)
                    (adjust-count! collection new-element 1))))
            (values collection object))
          (lambda (object)
            (adjust-count! collection element -1)
            (values collection object)))
        (failure
          (lambda (object)
            (adjust-count! collection element 1)
            (values collection object))
          (lambda (object) (values collection object))))))
