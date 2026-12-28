(define-library
  (srfi 225)

  (import
    (scheme base)
    (srfi 1)
    (srfi 128)
    (srfi 225 core)
    (srfi 225 default-impl)
    (srfi 225 indexes))

  (export
    ;; predicates
    dictionary?
    dict-empty?
    dict-contains?
    dict=?
    dict-pure?

    ;; lookup
    dict-ref
    dict-ref/default
    dict-comparator

    ;; mutation
    dict-set!
    dict-adjoin!
    dict-delete!
    dict-delete-all!
    dict-replace!
    dict-intern!
    dict-update!
    dict-update/default!
    dict-pop!
    dict-map
    dict-filter
    dict-remove
    dict-find-update!

    ;; whole dictionary
    dict-size
    dict-count
    dict-any
    dict-every
    dict-keys
    dict-values
    dict-entries
    dict-fold
    dict-map->list
    dict->alist

    ;; iteration
    dict-for-each
    dict->generator
    dict-set!-accumulator
    dict-adjoin!-accumulator

    ;; dictionary type descriptors
    dto?
    dto-ref

    ;; exceptions
    dictionary-error
    dictionary-error?
    dictionary-message
    dictionary-irritants)
  (export
    ;; required
    dictionary?-id
    dict-find-update!-id
    dict-comparator-id
    dict-pure?-id
    dict-size-id

    ;; extra
    dict->alist-id
    dict-adjoin!-accumulator-id
    dict-adjoin!-id
    dict-any-id
    dict-contains?-id
    dict-count-id
    dict-delete-all!-id
    dict-delete!-id
    dict-empty?-id
    dict-entries-id
    dict-every-id
    dict-filter-id
    dict-fold-id
    dict-for-each-id
    dict-intern!-id
    dict-keys-id
    dict-map->list-id
    dict-map-id
    dict-pop!-id
    dict-ref-id
    dict-ref/default-id
    dict-remove-id
    dict-replace!-id
    dict-set!-accumulator-id
    dict-set!-id
    dict-update!-id
    dict-update/default!-id
    dict-values-id
    dict=?-id
    dict->generator-id)
  (export make-dto)

  ;; common implementations
  (import (srfi 225 alist-impl))
  (export
    make-alist-dto
    eqv-alist-dto
    equal-alist-dto)

  ;; library-dependent DTO exports
  ;; and implementations
  ;;
  ;;srfi-69-dto
  ;;hash-table-dto
  ;;srfi-126-dto
  ;;mapping-dto
  ;;hash-mapping-dto

  (cond-expand
    ((library (srfi 69))
     (import (srfi 225 srfi-69-impl))
     (export srfi-69-dto))
    (else))

  (cond-expand
    ((library (srfi 125))
     (import (srfi 225 srfi-125-impl))
     (export hash-table-dto))
    (else))

  (cond-expand
    ((library (srfi 126))
     (import (srfi 225 srfi-126-impl))
     (export srfi-126-dto))
    (else))

  (cond-expand
    ((and (library (srfi 146))
          (library (srfi 146 hash)))
     (import (srfi 225 srfi-146-impl)
             (srfi 225 srfi-146-hash-impl))
     (export mapping-dto
             hash-mapping-dto))
    (else)))
