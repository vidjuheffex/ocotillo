(define (set comparator . elements)
  (from-list comparator #f elements))

(define (set-unfold comparator/stop stop/mapper mapper/successor successor/seed seed/comparator)
  (unfold-arguments comparator/stop stop/mapper mapper/successor successor/seed seed/comparator #f))

(define (set-contains? collection element)
  (collection-contains? (check-set collection) element))

(define (set-empty? collection)
  (collection-empty? (check-set collection)))

(define (set-disjoint? first second)
  (collection-disjoint? (check-set first) (check-set second)))

(define (set-member collection element default)
  (collection-member (check-set collection) element default))

(define (set-element-comparator collection)
  (collection-comparator (check-set collection)))

(define (set-adjoin collection . elements)
  (adjoin-list! (collection-copy (check-set collection)) elements))

(define (set-adjoin! collection . elements)
  (adjoin-list! (check-set collection) elements))

(define (set-delete collection . elements)
  (delete-list! (collection-copy (check-set collection)) elements))

(define (set-delete! collection . elements)
  (delete-list! (check-set collection) elements))

(define (set-delete-all collection elements)
  (delete-list! (collection-copy (check-set collection)) elements))

(define (set-delete-all! collection elements)
  (delete-list! (check-set collection) elements))

(define (set-replace collection element)
  (replace-element! (collection-copy (check-set collection)) element))

(define (set-replace! collection element)
  (replace-element! (check-set collection) element))

(define (set-search! collection element failure success)
  (collection-search! (check-set collection) element failure success))

(define (set-size collection)
  (collection-size (check-set collection)))

(define (set-find predicate collection failure)
  (collection-find predicate (check-set collection) failure))

(define (set-count predicate collection)
  (collection-count predicate (check-set collection)))

(define (set-any? predicate collection)
  (collection-any? predicate (check-set collection)))

(define (set-every? predicate collection)
  (collection-every? predicate (check-set collection)))

(define (set-map comparator/proc proc/comparator collection)
  (map-arguments comparator/proc proc/comparator (check-set collection)))

(define (set-for-each proc collection)
  (for-each-element proc (check-set collection)))

(define (set-fold proc seed collection)
  (fold-elements proc seed (check-set collection)))

(define (set-filter predicate collection)
  (filter-collection predicate (check-set collection)))

(define (set-filter! predicate collection)
  (filter-collection! predicate (check-set collection)))

(define (set-remove predicate collection)
  (filter-collection (lambda (element) (not (predicate element))) (check-set collection)))

(define (set-remove! predicate collection)
  (filter-collection! (lambda (element) (not (predicate element))) (check-set collection)))

(define (set-partition predicate collection)
  (partition-collection predicate (check-set collection)))

(define (set-partition! predicate collection)
  (partition-collection! predicate (check-set collection)))

(define (set-copy collection)
  (collection-copy (check-set collection)))

(define (set->list collection)
  (collection->list (check-set collection)))

(define (list->set comparator elements)
  (from-list comparator #f elements))

(define (list->set! collection elements)
  (adjoin-list! (check-set collection) elements))

(define (set=? first . rest)
  (compare-many check-set '= first rest))

(define (set<? first . rest)
  (compare-many check-set '< first rest))

(define (set>? first . rest)
  (compare-many check-set '> first rest))

(define (set<=? first . rest)
  (compare-many check-set '<= first rest))

(define (set>=? first . rest)
  (compare-many check-set '>= first rest))

(define (set-union first . rest)
  (combine-many check-set 'union first rest))

(define (set-union! first . rest)
  (combine-many! check-set 'union first rest))

(define (set-intersection first . rest)
  (combine-many check-set 'intersection first rest))

(define (set-intersection! first . rest)
  (combine-many! check-set 'intersection first rest))

(define (set-difference first . rest)
  (combine-many check-set 'difference first rest))

(define (set-difference! first . rest)
  (combine-many! check-set 'difference first rest))

(define (set-xor first second)
  (combine-many check-set 'xor first (list second)))

(define (set-xor! first second)
  (combine-many! check-set 'xor first (list second)))

(define (bag comparator . elements)
  (from-list comparator #t elements))

(define (bag-unfold comparator/stop stop/mapper mapper/successor successor/seed seed/comparator)
  (unfold-arguments comparator/stop stop/mapper mapper/successor successor/seed seed/comparator #t))

(define (bag-contains? collection element)
  (collection-contains? (check-bag collection) element))

(define (bag-empty? collection)
  (collection-empty? (check-bag collection)))

(define (bag-disjoint? first second)
  (collection-disjoint? (check-bag first) (check-bag second)))

(define (bag-member collection element default)
  (collection-member (check-bag collection) element default))

(define (bag-element-comparator collection)
  (collection-comparator (check-bag collection)))

(define (bag-adjoin collection . elements)
  (adjoin-list! (collection-copy (check-bag collection)) elements))

(define (bag-adjoin! collection . elements)
  (adjoin-list! (check-bag collection) elements))

(define (bag-delete collection . elements)
  (delete-list! (collection-copy (check-bag collection)) elements))

(define (bag-delete! collection . elements)
  (delete-list! (check-bag collection) elements))

(define (bag-delete-all collection elements)
  (delete-list! (collection-copy (check-bag collection)) elements))

(define (bag-delete-all! collection elements)
  (delete-list! (check-bag collection) elements))

(define (bag-replace collection element)
  (replace-element! (collection-copy (check-bag collection)) element))

(define (bag-replace! collection element)
  (replace-element! (check-bag collection) element))

(define (bag-search! collection element failure success)
  (collection-search! (check-bag collection) element failure success))

(define (bag-size collection)
  (collection-size (check-bag collection)))

(define (bag-find predicate collection failure)
  (collection-find predicate (check-bag collection) failure))

(define (bag-count predicate collection)
  (collection-count predicate (check-bag collection)))

(define (bag-any? predicate collection)
  (collection-any? predicate (check-bag collection)))

(define (bag-every? predicate collection)
  (collection-every? predicate (check-bag collection)))

(define (bag-map comparator/proc proc/comparator collection)
  (map-arguments comparator/proc proc/comparator (check-bag collection)))

(define (bag-for-each proc collection)
  (for-each-element proc (check-bag collection)))

(define (bag-fold proc seed collection)
  (fold-elements proc seed (check-bag collection)))

(define (bag-filter predicate collection)
  (filter-collection predicate (check-bag collection)))

(define (bag-filter! predicate collection)
  (filter-collection! predicate (check-bag collection)))

(define (bag-remove predicate collection)
  (filter-collection (lambda (element) (not (predicate element))) (check-bag collection)))

(define (bag-remove! predicate collection)
  (filter-collection! (lambda (element) (not (predicate element))) (check-bag collection)))

(define (bag-partition predicate collection)
  (partition-collection predicate (check-bag collection)))

(define (bag-partition! predicate collection)
  (partition-collection! predicate (check-bag collection)))

(define (bag-copy collection)
  (collection-copy (check-bag collection)))

(define (bag->list collection)
  (collection->list (check-bag collection)))

(define (list->bag comparator elements)
  (from-list comparator #t elements))

(define (list->bag! collection elements)
  (adjoin-list! (check-bag collection) elements))

(define (bag=? first . rest)
  (compare-many check-bag '= first rest))

(define (bag<? first . rest)
  (compare-many check-bag '< first rest))

(define (bag>? first . rest)
  (compare-many check-bag '> first rest))

(define (bag<=? first . rest)
  (compare-many check-bag '<= first rest))

(define (bag>=? first . rest)
  (compare-many check-bag '>= first rest))

(define (bag-union first . rest)
  (combine-many check-bag 'union first rest))

(define (bag-union! first . rest)
  (combine-many! check-bag 'union first rest))

(define (bag-intersection first . rest)
  (combine-many check-bag 'intersection first rest))

(define (bag-intersection! first . rest)
  (combine-many! check-bag 'intersection first rest))

(define (bag-difference first . rest)
  (combine-many check-bag 'difference first rest))

(define (bag-difference! first . rest)
  (combine-many! check-bag 'difference first rest))

(define (bag-xor first second)
  (combine-many check-bag 'xor first (list second)))

(define (bag-xor! first second)
  (combine-many! check-bag 'xor first (list second)))

(define (bag-sum first . rest)
  (combine-many check-bag 'sum first rest))

(define (bag-sum! first . rest)
  (combine-many! check-bag 'sum first rest))

(define (bag-product n collection)
  (scale-bag n (check-bag collection)))

(define (bag-product! n collection)
  (check-bag collection)
  (require-writable collection)
  (commit-collection! collection (scale-bag n collection)))

(define (bag-unique-size collection)
  (collection-unique-size (check-bag collection)))

(define (bag-element-count collection element)
  (element-count (check-bag collection) element))

(define (bag-for-each-unique proc collection)
  (for-each-unique proc (check-bag collection)))

(define (bag-fold-unique proc seed collection)
  (fold-unique proc seed (check-bag collection)))

(define (bag-increment! collection element count)
  (check-bag collection)
  (unless (exact-integer? count) (error "expected exact integer count" count))
  (adjust-count! collection element count))

(define (bag-decrement! collection element count)
  (check-bag collection)
  (unless (exact-integer? count) (error "expected exact integer count" count))
  (adjust-count! collection element (- count)))

(define (bag->set collection)
  (convert-collection (check-bag collection) #f))

(define (set->bag collection)
  (convert-collection (check-set collection) #t))

(define (set->bag! target source)
  (check-bag target)
  (check-set source)
  (check-comparator target source)
  (combine-many! check-bag 'sum target (list (set->bag source))))

(define (bag->alist collection)
  (fold-unique (lambda (element count result) (cons (cons element count) result))
               '() (check-bag collection)))

(define (alist->bag comparator alist)
  (let ((result (make-collection comparator #t))
        (seen (make-collection comparator #f)))
    ;; Keep the first association, including a zero-count association.
    (for-each
      (lambda (association)
        (let ((element (car association)) (count (cdr association)))
          (unless (and (exact-integer? count) (>= count 0))
            (error "bag count must be a nonnegative exact integer" count))
          (unless (collection-contains? seen element)
            (adjust-count! seen element 1)
            (write-count! result element count #f))))
      alist)
    result))

(define set-comparator (c:make-comparator set? set=? #f collection-hash))
(define bag-comparator (c:make-comparator bag? bag=? #f collection-hash))

;; As in the reference implementation, make the types distinct under
;; the default comparator as well as usable explicitly as nested keys.
(c:comparator-register-default! set-comparator)
(c:comparator-register-default! bag-comparator)
