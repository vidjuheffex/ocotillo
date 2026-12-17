;;> Compound objects keep an ordered sequence of subobjects in a private
;;> vector. Indexing takes constant time. Each call to compound-subobjects
;;> returns a fresh list, preserving the identity of its elements.
(define-library (srfi 222)
  (export make-compound compound? compound-subobjects compound-length
          compound-ref compound-map compound-map->list compound-filter
          compound-predicate compound-access)
  (import (scheme base) (only (srfi 1) filter) (ocotillo compound))
  (begin
    (define (compound-subobjects obj)
      (if (compound? obj) (vector->list (compound-items obj)) (list obj)))

    (define (make-compound . objs)
      (wrap (list->vector (apply append (map compound-subobjects objs)))))

    (define (compound-length obj)
      (if (compound? obj) (vector-length (compound-items obj)) 1))

    (define (compound-ref obj k)
      (unless (and (exact-integer? k) (<= 0 k) (< k (compound-length obj)))
        (error "compound-ref: index out of range" k))
      (if (compound? obj) (vector-ref (compound-items obj) k) obj))

    (define (compound-map->list mapper obj)
      (map mapper (compound-subobjects obj)))

    (define (compound-map mapper obj)
      (apply make-compound (compound-map->list mapper obj)))

    (define (compound-filter pred obj)
      (wrap (list->vector (filter pred (compound-subobjects obj)))))))
