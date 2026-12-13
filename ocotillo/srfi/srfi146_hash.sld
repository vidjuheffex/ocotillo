;;> Persistent hash mappings (SRFI 146 hash). Bitmap-indexed HAMTs share
;;> unchanged branches, preserve key representatives and resolve full-hash
;;> collisions with the key comparator. Hash codes are reduced to 64 bits.
;;> The five exempt equality predicates have canonical fallback hashes.
;;> Linear updates are functional. Hashmap comparators are opt-in to the
;;> default comparator registry.
(define-library (srfi 146 hash)
  (export hashmap
          hashmap-unfold
          hashmap?
          hashmap-contains?
          hashmap-empty?
          hashmap-disjoint?
          hashmap-ref
          hashmap-ref/default
          hashmap-key-comparator
          hashmap-adjoin
          hashmap-adjoin!
          hashmap-set
          hashmap-set!
          hashmap-replace
          hashmap-replace!
          hashmap-delete
          hashmap-delete!
          hashmap-delete-all
          hashmap-delete-all!
          hashmap-intern
          hashmap-intern!
          hashmap-update
          hashmap-update!
          hashmap-update/default
          hashmap-update!/default
          hashmap-pop
          hashmap-pop!
          hashmap-search
          hashmap-search!
          hashmap-size
          hashmap-find
          hashmap-count
          hashmap-any?
          hashmap-every?
          hashmap-keys
          hashmap-values
          hashmap-entries
          hashmap-map
          hashmap-map->list
          hashmap-for-each
          hashmap-fold
          hashmap-filter
          hashmap-filter!
          hashmap-remove
          hashmap-remove!
          hashmap-partition
          hashmap-partition!
          hashmap-copy
          hashmap->alist
          alist->hashmap
          alist->hashmap!
          hashmap=?
          hashmap<?
          hashmap>?
          hashmap<=?
          hashmap>=?
          hashmap-union
          hashmap-intersection
          hashmap-difference
          hashmap-xor
          hashmap-union!
          hashmap-intersection!
          hashmap-difference!
          hashmap-xor!
          make-hashmap-comparator
          hashmap-comparator
          comparator?)
  (import (scheme base) (scheme char) (srfi 128)
          (only ocotillo.runtime.mapping_api make_api api_ref))
  (begin
    (define ordered-library? #f)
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
    (define hashmap (api_ref ops "mapping"))
    (define hashmap-unfold (api_ref ops "mapping-unfold"))
    (define hashmap? (api_ref ops "mapping?"))
    (define hashmap-contains? (api_ref ops "mapping-contains?"))
    (define hashmap-empty? (api_ref ops "mapping-empty?"))
    (define hashmap-disjoint? (api_ref ops "mapping-disjoint?"))
    (define hashmap-ref (api_ref ops "mapping-ref"))
    (define hashmap-ref/default (api_ref ops "mapping-ref/default"))
    (define hashmap-key-comparator (api_ref ops "mapping-key-comparator"))
    (define hashmap-adjoin (api_ref ops "mapping-adjoin"))
    (define hashmap-adjoin! (api_ref ops "mapping-adjoin!"))
    (define hashmap-set (api_ref ops "mapping-set"))
    (define hashmap-set! (api_ref ops "mapping-set!"))
    (define hashmap-replace (api_ref ops "mapping-replace"))
    (define hashmap-replace! (api_ref ops "mapping-replace!"))
    (define hashmap-delete (api_ref ops "mapping-delete"))
    (define hashmap-delete! (api_ref ops "mapping-delete!"))
    (define hashmap-delete-all (api_ref ops "mapping-delete-all"))
    (define hashmap-delete-all! (api_ref ops "mapping-delete-all!"))
    (define hashmap-intern (api_ref ops "mapping-intern"))
    (define hashmap-intern! (api_ref ops "mapping-intern!"))
    (define hashmap-update (api_ref ops "mapping-update"))
    (define hashmap-update! (api_ref ops "mapping-update!"))
    (define hashmap-update/default (api_ref ops "mapping-update/default"))
    (define hashmap-update!/default (api_ref ops "mapping-update!/default"))
    (define hashmap-pop (api_ref ops "mapping-pop"))
    (define hashmap-pop! (api_ref ops "mapping-pop!"))
    (define hashmap-search (api_ref ops "mapping-search"))
    (define hashmap-search! (api_ref ops "mapping-search!"))
    (define hashmap-size (api_ref ops "mapping-size"))
    (define hashmap-find (api_ref ops "mapping-find"))
    (define hashmap-count (api_ref ops "mapping-count"))
    (define hashmap-any? (api_ref ops "mapping-any?"))
    (define hashmap-every? (api_ref ops "mapping-every?"))
    (define hashmap-keys (api_ref ops "mapping-keys"))
    (define hashmap-values (api_ref ops "mapping-values"))
    (define hashmap-entries (api_ref ops "mapping-entries"))
    (define hashmap-map (api_ref ops "mapping-map"))
    (define hashmap-map->list (api_ref ops "mapping-map->list"))
    (define hashmap-for-each (api_ref ops "mapping-for-each"))
    (define hashmap-fold (api_ref ops "mapping-fold"))
    (define hashmap-filter (api_ref ops "mapping-filter"))
    (define hashmap-filter! (api_ref ops "mapping-filter!"))
    (define hashmap-remove (api_ref ops "mapping-remove"))
    (define hashmap-remove! (api_ref ops "mapping-remove!"))
    (define hashmap-partition (api_ref ops "mapping-partition"))
    (define hashmap-partition! (api_ref ops "mapping-partition!"))
    (define hashmap-copy (api_ref ops "mapping-copy"))
    (define hashmap->alist (api_ref ops "mapping->alist"))
    (define alist->hashmap (api_ref ops "alist->mapping"))
    (define alist->hashmap! (api_ref ops "alist->mapping!"))
    (define hashmap=? (api_ref ops "mapping=?"))
    (define hashmap<? (api_ref ops "mapping<?"))
    (define hashmap>? (api_ref ops "mapping>?"))
    (define hashmap<=? (api_ref ops "mapping<=?"))
    (define hashmap>=? (api_ref ops "mapping>=?"))
    (define hashmap-union (api_ref ops "mapping-union"))
    (define hashmap-intersection (api_ref ops "mapping-intersection"))
    (define hashmap-difference (api_ref ops "mapping-difference"))
    (define hashmap-xor (api_ref ops "mapping-xor"))
    (define hashmap-union! (api_ref ops "mapping-union!"))
    (define hashmap-intersection! (api_ref ops "mapping-intersection!"))
    (define hashmap-difference! (api_ref ops "mapping-difference!"))
    (define hashmap-xor! (api_ref ops "mapping-xor!"))
    (define make-hashmap-comparator (api_ref ops "make-mapping-comparator"))
    (define hashmap-comparator (api_ref ops "mapping-comparator"))
  ))
