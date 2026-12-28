(define-library
  (srfi 225 srfi-146-hash-impl)
  (import (scheme base)
          (srfi 146 hash)
          (srfi 225 core)
          (srfi 225 default-impl)
          (srfi 225 indexes))
  (export hash-mapping-dto)
  (begin

    (define (prep-dto-arg proc)
      (lambda (dto . args)
        (apply proc args)))

    (define (hashmap-map* dto proc dict)
      (hashmap-map (lambda (key value)
                     (values key (proc key value)))
                   (dict-comparator dto dict) dict))

    (define (hashmap-find-update* dto dict key failure success)
      ;; Return a thunk through the escape, then tail-call the selected
      ;; SRFI 146 continuation without repacking its multiple values.
      (call/cc
        (lambda (return)
          (define-values (result ignored)
            (hashmap-search dict key
              (lambda (insert ignore)
                ((call/cc
                  (lambda (choose)
                    (return
                      (failure (lambda (v) (choose (lambda () (insert v #f))))
                               (lambda () (choose (lambda () (ignore #f))))))))))
              (lambda (k v update remove)
                ((call/cc
                  (lambda (choose)
                    (return
                      (success k v
                        (lambda (new-key new-value)
                          (choose (lambda () (update new-key new-value #f))))
                        (lambda () (choose (lambda () (remove #f))))))))))))
          result)))

    (define hash-mapping-dto
      (make-dto
        dictionary?-id (prep-dto-arg hashmap?)
        dict-pure?-id (lambda _ #t)
        dict-map-id hashmap-map*
        dict-empty?-id (prep-dto-arg hashmap-empty?)
        dict-contains?-id (prep-dto-arg hashmap-contains?)
        dict-ref-id (prep-dto-arg hashmap-ref)
        dict-ref/default-id (prep-dto-arg hashmap-ref/default)
        dict-set!-id (prep-dto-arg hashmap-set)
        dict-adjoin!-id (prep-dto-arg hashmap-adjoin)
        dict-delete!-id (prep-dto-arg hashmap-delete)
        dict-delete-all!-id (prep-dto-arg hashmap-delete-all)
        dict-replace!-id (prep-dto-arg hashmap-replace)
        dict-intern!-id (prep-dto-arg hashmap-intern)
        dict-update!-id (prep-dto-arg hashmap-update)
        dict-update/default!-id (prep-dto-arg hashmap-update/default)
        dict-pop!-id (prep-dto-arg hashmap-pop)
        dict-filter-id (prep-dto-arg hashmap-filter)
        dict-remove-id (prep-dto-arg hashmap-remove)
        dict-find-update!-id hashmap-find-update*
        dict-size-id (prep-dto-arg hashmap-size)
        dict-count-id (prep-dto-arg hashmap-count)
        dict-keys-id (prep-dto-arg hashmap-keys)
        dict-values-id (prep-dto-arg hashmap-values)
        dict-entries-id (prep-dto-arg hashmap-entries)
        dict-fold-id (prep-dto-arg hashmap-fold)
        dict-map->list-id (prep-dto-arg hashmap-map->list)
        dict->alist-id (prep-dto-arg hashmap->alist)
        dict-comparator-id (prep-dto-arg hashmap-key-comparator)))))
