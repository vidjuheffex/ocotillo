;;> Compound objects keep an ordered sequence of subobjects in a private
;;> vector. Indexing takes constant time. Each call to compound-subobjects
;;> returns a fresh list, preserving the identity of its elements.
(define-library (srfi 222)
  (export make-compound compound? compound-subobjects compound-length
          compound-ref compound-map compound-map->list compound-filter
          compound-predicate compound-access)
  (import (scheme base) (only (srfi 1) filter))
  (begin
    (define-record-type <compound>
      (wrap items)
      compound?
      (items compound-items))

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
      (wrap (list->vector (filter pred (compound-subobjects obj)))))

    ;; Test the object first. A matching subobject or accessor result may be #f.
    (define (compound-access predicate accessor default obj)
      (cond
        ((predicate obj) (accessor obj))
        ((compound? obj)
         (let ((items (compound-items obj)))
           (let loop ((i 0))
             (cond ((= i (vector-length items)) default)
                   ((predicate (vector-ref items i)) (accessor (vector-ref items i)))
                   (else (loop (+ i 1)))))))
        (else default)))

    (define (compound-predicate pred obj)
      (compound-access pred (lambda (match) #t) #f obj))))
