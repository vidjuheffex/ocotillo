;;> General sets and multiplicity-counted bags using SRFI 128 comparators
;;> and the SRFI 125 hash-table library. Functional operations allocate
;;> independent collections; linear updates may reuse the first collection.
;;> Built-in equality predicates can be used without an explicit hash;
;;> other comparators must be hashable. All operations on multiple
;;> collections require the same element comparator object.
;;> Map and unfold accept both the published comparator-first and the
;;> recommended SRFI 125-style orders. Elements must remain stable while
;;> stored, and mutation during traversal is rejected.
(define-library (srfi 113)
  (export set
          set-unfold
          set?
          set-contains?
          set-empty?
          set-disjoint?
          set-member
          set-element-comparator
          set-adjoin
          set-adjoin!
          set-replace
          set-replace!
          set-delete
          set-delete!
          set-delete-all
          set-delete-all!
          set-search!
          set-size
          set-find
          set-count
          set-any?
          set-every?
          set-map
          set-for-each
          set-fold
          set-filter
          set-remove
          set-partition
          set-filter!
          set-remove!
          set-partition!
          set-copy
          set->list
          list->set!
          set=?
          set<?
          set>?
          set<=?
          set>=?
          set-union
          set-intersection
          set-difference
          set-xor
          set-union!
          set-intersection!
          set-difference!
          set-xor!
          set-comparator
          list->set
          bag
          bag-unfold
          bag?
          bag-contains?
          bag-empty?
          bag-disjoint?
          bag-member
          bag-element-comparator
          bag-adjoin
          bag-adjoin!
          bag-replace
          bag-replace!
          bag-delete
          bag-delete!
          bag-delete-all
          bag-delete-all!
          bag-search!
          bag-size
          bag-find
          bag-count
          bag-any?
          bag-every?
          bag-map
          bag-for-each
          bag-fold
          bag-filter
          bag-remove
          bag-partition
          bag-filter!
          bag-remove!
          bag-partition!
          bag-copy
          bag->list
          list->bag!
          bag=?
          bag<?
          bag>?
          bag<=?
          bag>=?
          bag-union
          bag-intersection
          bag-difference
          bag-xor
          bag-union!
          bag-intersection!
          bag-difference!
          bag-xor!
          bag-comparator
          list->bag
          bag-sum
          bag-sum!
          bag-product
          bag-product!
          bag-unique-size
          bag-element-count
          bag-for-each-unique
          bag-fold-unique
          bag-increment!
          bag-decrement!
          bag->set
          set->bag
          set->bag!
          bag->alist
          alist->bag)
  (import (scheme base)
          (only (scheme char) string-ci=?)
          (prefix (srfi 128) c:)
          (prefix (srfi 125) h:))
  (include "113.core.scm")
  (include "113.operations.scm")
  (include "113.api.scm"))
