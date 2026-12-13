;; Functional and linear collection operations.
(define (map-collection comparator proc collection)
  (let ((result (make-collection comparator (collection-multi? collection))))
    ;; A bag's mapping procedure runs once per occurrence, not once per
    ;; distinct representative. Stateful mappers are valid Scheme code.
    (for-each-element (lambda (element) (adjust-count! result (proc element) 1))
                      collection)
    result))

(define (map-arguments a b collection)
  (if (c:comparator? a)
      (map-collection a b collection)
      (map-collection b a collection)))

(define (filter-collection predicate collection)
  (let ((result (empty-like collection)))
    (for-each-element
      (lambda (element) (when (predicate element) (adjust-count! result element 1)))
      collection)
    result))

(define (partition-collection predicate collection)
  (let ((yes (empty-like collection)) (no (empty-like collection)))
    (for-each-element
      (lambda (element) (adjust-count! (if (predicate element) yes no) element 1))
      collection)
    (values yes no)))

(define (partition-collection! predicate collection)
  (require-writable collection)
  (call-with-values (lambda () (partition-collection predicate collection))
    (lambda (yes no)
      (commit-collection! collection yes)
      (values collection no))))

(define (filter-collection! predicate collection)
  (require-writable collection)
  (commit-collection! collection (filter-collection predicate collection)))

(define (collection-disjoint? first second)
  (check-comparator first second)
  (call-with-current-continuation
    (lambda (return)
      (for-each-unique
        (lambda (element count)
          (when (collection-contains? second element) (return #f)))
        first)
      #t)))

(define (subset? first second)
  (and (<= (collection-unique-size first) (collection-unique-size second))
       (call-with-current-continuation
         (lambda (return)
           (for-each-unique
             (lambda (element count)
               (when (> count (element-count second element)) (return #f)))
             first)
           #t))))

(define (same-contents? first second)
  (and (= (collection-unique-size first) (collection-unique-size second))
       (subset? first second) (subset? second first)))

(define (proper-subset? first second)
  (and (subset? first second) (not (subset? second first))))

(define (compare-two relation first second)
  (case relation
    ((=) (same-contents? first second))
    ((<) (proper-subset? first second))
    ((>) (proper-subset? second first))
    ((<=) (subset? first second))
    ((>=) (subset? second first))
    (else (error "unknown collection comparison" relation))))

(define (compare-many check relation first rest)
  (check-collections check first rest)
  (let loop ((left first) (others rest))
    (or (null? others)
        (and (compare-two relation left (car others))
             (loop (car others) (cdr others))))))

(define (combine-count operation a b)
  (case operation
    ((union) (max a b))
    ((intersection) (min a b))
    ((difference) (max 0 (- a b)))
    ((xor) (abs (- a b)))
    ((sum) (+ a b))
    (else (error "unknown collection operation" operation))))

;; Read the original operands, write a fresh result, and retain the
;; representative from the first operand in which a member appears.
(define (combine-two operation first second)
  (let ((result (empty-like first)))
    (for-each-unique
      (lambda (element count)
        (write-count! result element
                      (combine-count operation count (element-count second element))
                      #f))
      first)
    (when (memq operation '(union xor sum))
      (for-each-unique
        (lambda (element count)
          (unless (collection-contains? first element)
            (write-count! result element count #f)))
        second))
    result))

(define (combine-many check operation first rest)
  (check-collections check first rest)
  (if (null? rest)
      (collection-copy first)
      (let loop ((result first) (others rest))
        (if (null? others)
            result
            (loop (combine-two operation result (car others)) (cdr others))))))

(define (combine-many! check operation first rest)
  (check first)
  (require-writable first)
  (commit-collection! first (combine-many check operation first rest)))

(define (scale-bag n collection)
  (unless (and (exact-integer? n) (>= n 0))
    (error "bag-product requires a nonnegative exact integer" n))
  (let ((result (empty-like collection)))
    (unless (= n 0)
      (for-each-unique
        (lambda (element count) (write-count! result element (* n count) #f))
        collection))
    result))

(define (convert-collection collection multi?)
  (let ((result (make-collection (collection-comparator collection) multi?)))
    (for-each-unique
      (lambda (element count) (write-count! result element (if multi? count 1) #f))
      collection)
    result))

;; This uses only distinct associations, so hashing large multiplicities
;; does not expand a bag. The sum is order-independent. Key hashes come
;; from the same equality policy used by the collection's table.
(define (collection-hash collection)
  (let ((hash (collection-key-hash collection)))
    (c:number-hash
      (fold-unique
        (lambda (element count total)
          (+ total (c:number-hash (+ (* 33 (hash element)) count))))
        (if (collection-multi? collection) 2 1)
        collection))))
