;;> Ordered persistent mappings (SRFI 146). AVL trees cache height and size;
;;> search, insertion, deletion, ordered ranges and splitting follow the
;;> balanced tree paths. Ordered constructors build from sorted input.
;;> Linear-update operations are purely functional. Comparator identity is
;;> required for multi-map operations except mapping=? and explicit catenate.
;;> Mapping comparators are available for explicit SRFI 128 registration;
;;> importing the library does not alter the default comparator registry.
(define-library (srfi 146)
  (export mapping
          mapping-unfold
          mapping/ordered
          mapping-unfold/ordered
          mapping?
          mapping-contains?
          mapping-empty?
          mapping-disjoint?
          mapping-ref
          mapping-ref/default
          mapping-key-comparator
          mapping-adjoin
          mapping-adjoin!
          mapping-set
          mapping-set!
          mapping-replace
          mapping-replace!
          mapping-delete
          mapping-delete!
          mapping-delete-all
          mapping-delete-all!
          mapping-intern
          mapping-intern!
          mapping-update
          mapping-update!
          mapping-update/default
          mapping-update!/default
          mapping-pop
          mapping-pop!
          mapping-search
          mapping-search!
          mapping-size
          mapping-find
          mapping-count
          mapping-any?
          mapping-every?
          mapping-keys
          mapping-values
          mapping-entries
          mapping-map
          mapping-map->list
          mapping-for-each
          mapping-fold
          mapping-filter
          mapping-filter!
          mapping-remove
          mapping-remove!
          mapping-partition
          mapping-partition!
          mapping-copy
          mapping->alist
          alist->mapping
          alist->mapping!
          alist->mapping/ordered
          alist->mapping/ordered!
          mapping=?
          mapping<?
          mapping>?
          mapping<=?
          mapping>=?
          mapping-union
          mapping-intersection
          mapping-difference
          mapping-xor
          mapping-union!
          mapping-intersection!
          mapping-difference!
          mapping-xor!
          make-mapping-comparator
          mapping-comparator
          mapping-min-key
          mapping-max-key
          mapping-min-value
          mapping-max-value
          mapping-key-predecessor
          mapping-key-successor
          mapping-range=
          mapping-range<
          mapping-range>
          mapping-range<=
          mapping-range>=
          mapping-range=!
          mapping-range<!
          mapping-range>!
          mapping-range<=!
          mapping-range>=!
          mapping-split
          mapping-catenate
          mapping-catenate!
          mapping-map/monotone
          mapping-map/monotone!
          mapping-fold/reverse
          comparator?
          mapping-min-entry
          mapping-max-entry
          mapping-split!)
  (import (scheme base) (scheme char) (srfi 128)
          (only ocotillo.runtime.mapping_api make_api api_ref))
  (begin
    (define ordered-library? #t)
    (define ops
      (make_api ordered-library?
                comparator? comparator-ordered? comparator-hashable?
                comparator-type-test-predicate comparator-equality-predicate
                comparator-ordering-predicate comparator-hash-function
                make-comparator make-default-comparator
                (comparator-hash-function (make-eq-comparator))
                (comparator-hash-function (make-eqv-comparator))
                (comparator-hash-function (make-equal-comparator))
                string=? string-ci=? string-hash string-ci-hash))
    (define mapping (api_ref ops "mapping"))
    (define mapping-unfold (api_ref ops "mapping-unfold"))
    (define mapping/ordered (api_ref ops "mapping/ordered"))
    (define mapping-unfold/ordered (api_ref ops "mapping-unfold/ordered"))
    (define mapping? (api_ref ops "mapping?"))
    (define mapping-contains? (api_ref ops "mapping-contains?"))
    (define mapping-empty? (api_ref ops "mapping-empty?"))
    (define mapping-disjoint? (api_ref ops "mapping-disjoint?"))
    (define mapping-ref (api_ref ops "mapping-ref"))
    (define mapping-ref/default (api_ref ops "mapping-ref/default"))
    (define mapping-key-comparator (api_ref ops "mapping-key-comparator"))
    (define mapping-adjoin (api_ref ops "mapping-adjoin"))
    (define mapping-adjoin! (api_ref ops "mapping-adjoin!"))
    (define mapping-set (api_ref ops "mapping-set"))
    (define mapping-set! (api_ref ops "mapping-set!"))
    (define mapping-replace (api_ref ops "mapping-replace"))
    (define mapping-replace! (api_ref ops "mapping-replace!"))
    (define mapping-delete (api_ref ops "mapping-delete"))
    (define mapping-delete! (api_ref ops "mapping-delete!"))
    (define mapping-delete-all (api_ref ops "mapping-delete-all"))
    (define mapping-delete-all! (api_ref ops "mapping-delete-all!"))
    (define mapping-intern (api_ref ops "mapping-intern"))
    (define mapping-intern! (api_ref ops "mapping-intern!"))
    (define mapping-update (api_ref ops "mapping-update"))
    (define mapping-update! (api_ref ops "mapping-update!"))
    (define mapping-update/default (api_ref ops "mapping-update/default"))
    (define mapping-update!/default (api_ref ops "mapping-update!/default"))
    (define mapping-pop (api_ref ops "mapping-pop"))
    (define mapping-pop! (api_ref ops "mapping-pop!"))
    (define mapping-search (api_ref ops "mapping-search"))
    (define mapping-search! (api_ref ops "mapping-search!"))
    (define mapping-size (api_ref ops "mapping-size"))
    (define mapping-find (api_ref ops "mapping-find"))
    (define mapping-count (api_ref ops "mapping-count"))
    (define mapping-any? (api_ref ops "mapping-any?"))
    (define mapping-every? (api_ref ops "mapping-every?"))
    (define mapping-keys (api_ref ops "mapping-keys"))
    (define mapping-values (api_ref ops "mapping-values"))
    (define mapping-entries (api_ref ops "mapping-entries"))
    (define mapping-map (api_ref ops "mapping-map"))
    (define mapping-map->list (api_ref ops "mapping-map->list"))
    (define mapping-for-each (api_ref ops "mapping-for-each"))
    (define mapping-fold (api_ref ops "mapping-fold"))
    (define mapping-filter (api_ref ops "mapping-filter"))
    (define mapping-filter! (api_ref ops "mapping-filter!"))
    (define mapping-remove (api_ref ops "mapping-remove"))
    (define mapping-remove! (api_ref ops "mapping-remove!"))
    (define mapping-partition (api_ref ops "mapping-partition"))
    (define mapping-partition! (api_ref ops "mapping-partition!"))
    (define mapping-copy (api_ref ops "mapping-copy"))
    (define mapping->alist (api_ref ops "mapping->alist"))
    (define alist->mapping (api_ref ops "alist->mapping"))
    (define alist->mapping! (api_ref ops "alist->mapping!"))
    (define alist->mapping/ordered (api_ref ops "alist->mapping/ordered"))
    (define alist->mapping/ordered! (api_ref ops "alist->mapping/ordered!"))
    (define mapping=? (api_ref ops "mapping=?"))
    (define mapping<? (api_ref ops "mapping<?"))
    (define mapping>? (api_ref ops "mapping>?"))
    (define mapping<=? (api_ref ops "mapping<=?"))
    (define mapping>=? (api_ref ops "mapping>=?"))
    (define mapping-union (api_ref ops "mapping-union"))
    (define mapping-intersection (api_ref ops "mapping-intersection"))
    (define mapping-difference (api_ref ops "mapping-difference"))
    (define mapping-xor (api_ref ops "mapping-xor"))
    (define mapping-union! (api_ref ops "mapping-union!"))
    (define mapping-intersection! (api_ref ops "mapping-intersection!"))
    (define mapping-difference! (api_ref ops "mapping-difference!"))
    (define mapping-xor! (api_ref ops "mapping-xor!"))
    (define make-mapping-comparator (api_ref ops "make-mapping-comparator"))
    (define mapping-comparator (api_ref ops "mapping-comparator"))
    (define mapping-min-key (api_ref ops "mapping-min-key"))
    (define mapping-max-key (api_ref ops "mapping-max-key"))
    (define mapping-min-value (api_ref ops "mapping-min-value"))
    (define mapping-max-value (api_ref ops "mapping-max-value"))
    (define mapping-key-predecessor (api_ref ops "mapping-key-predecessor"))
    (define mapping-key-successor (api_ref ops "mapping-key-successor"))
    (define mapping-range= (api_ref ops "mapping-range="))
    (define mapping-range< (api_ref ops "mapping-range<"))
    (define mapping-range> (api_ref ops "mapping-range>"))
    (define mapping-range<= (api_ref ops "mapping-range<="))
    (define mapping-range>= (api_ref ops "mapping-range>="))
    (define mapping-range=! (api_ref ops "mapping-range=!"))
    (define mapping-range<! (api_ref ops "mapping-range<!"))
    (define mapping-range>! (api_ref ops "mapping-range>!"))
    (define mapping-range<=! (api_ref ops "mapping-range<=!"))
    (define mapping-range>=! (api_ref ops "mapping-range>=!"))
    (define mapping-split (api_ref ops "mapping-split"))
    (define mapping-catenate (api_ref ops "mapping-catenate"))
    (define mapping-catenate! (api_ref ops "mapping-catenate!"))
    (define mapping-map/monotone (api_ref ops "mapping-map/monotone"))
    (define mapping-map/monotone! (api_ref ops "mapping-map/monotone!"))
    (define mapping-fold/reverse (api_ref ops "mapping-fold/reverse"))
    (define mapping-min-entry (api_ref ops "mapping-min-entry"))
    (define mapping-max-entry (api_ref ops "mapping-max-entry"))
    (define mapping-split! (api_ref ops "mapping-split!"))
  ))
