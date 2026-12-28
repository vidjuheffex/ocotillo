;; Only this library can resize the backing vector. The record keeps
;; flexvectors disjoint from ordinary, fixed-length Scheme vectors.
(define-record-type Flexvector
  (%make-flexvector storage)
  flexvector?
  (storage vec))

(define (flexvector-length fv) (vector-length (vec fv)))

(define (make-flexvector size . fill)
  (assume (and (exact-integer? size) (>= size 0)))
  (%make-flexvector (apply make-vector size fill)))

(define (list->flexvector xs)
  (%make-flexvector (list->vector xs)))

(define (flexvector . xs)
  (list->flexvector xs))

(define (flexvector-ref fv index)
  (assume (and (exact-integer? index) (< -1 index (flexvector-length fv))))
  (vector-ref (vec fv) index))

(define (flexvector-set! fv index x)
  (assume (exact-integer? index))
  (if (= index (flexvector-length fv))
      (flexvector-add-back! fv x)
      (let ((old (flexvector-ref fv index)))
        (vector-set! (vec fv) index x)
        old)))

(define (flexvector-add! fv i . xs)
  (flexvector-add-all! fv i xs))

(define flexvector-add-back!
  (case-lambda
    ((fv x) (.append (vec fv) x) fv)
    ((fv . xs) (.extend (vec fv) (list->vector xs)) fv)))

(define (flexvector-add-all! fv i xs)
  (assume (and (exact-integer? i) (<= 0 i (flexvector-length fv))))
  (operator..setitem (vec fv) (builtins..slice i i) (list->vector xs))
  fv)

(define (flexvector-remove! fv i)
  (assume (and (exact-integer? i) (< -1 i (flexvector-length fv))))
  (.pop (vec fv) i))

(define (bound fv i)
  (assume (exact-integer? i))
  (max 0 (min i (flexvector-length fv))))

(define flexvector-remove-range!
  (case-lambda
    ((fv start) (flexvector-remove-range! fv start (flexvector-length fv)))
    ((fv start end)
     (assume (<= start end))
     (operator..delitem (vec fv) (builtins..slice (bound fv start) (bound fv end)))
     fv)))

(define (flexvector-clear! fv)
  (.clear (vec fv))
  fv)

(define copy-range
  (case-lambda
    ((v) (vector-copy v))
    ((v start) (copy-range v start (vector-length v)))
    ((v start end)
     (assume (and (exact-integer? start) (exact-integer? end) (<= start end)))
     (vector-copy v (max 0 start) (max 0 end)))))

(define (vector->flexvector v . bounds)
  (assume (vector? v))
  (%make-flexvector (apply copy-range v bounds)))

(define (flexvector->vector fv . bounds)
  (apply copy-range (vec fv) bounds))

(define flexvector-filter/index!
  (case-lambda
    ((pred? fv)
      (assume (flexvector? fv))
      (let ((v (vec fv)) (len (flexvector-length fv)))
        (let lp ((i 0) (j 0))
          (cond
            ((>= i len)
              (flexvector-remove-range! fv j)
              fv)
            ((pred? i (vector-ref v i))
              (unless (= i j) (vector-set! v j (vector-ref v i)))
              (lp (+ i 1) (+ j 1)))
            (else
              (lp (+ i 1) j))))))
    ((pred? fv . fvs)
      (assume (flexvector? fv))
      (let ((v (vec fv)) (len (flexvector-length fv)))
        (let lp ((i 0) (j 0))
          (cond
            ((>= i len)
              (flexvector-remove-range! fv j)
              fv)
            ((apply pred?
                    i
                    (vector-ref v i)
                    (map (lambda (fv) (flexvector-ref fv i)) fvs))
              (unless (= i j) (vector-set! v j (vector-ref v i)))
              (lp (+ i 1) (+ j 1)))
            (else
              (lp (+ i 1) j))))))))

(define (flexvector-copy fv . bounds)
  (%make-flexvector (apply flexvector->vector fv bounds)))

;; Slice assignment snapshots overlapping copies and extends the list
;; if the destination extends past its previous end.
(define (copy-slice! to at from start end reverse?)
  (assume (and (exact-integer? at) (<= 0 at (flexvector-length to))))
  (let ((items (copy-range (vec from) start end)))
    (when reverse? (.reverse items))
    (operator..setitem (vec to) (builtins..slice at (+ at (vector-length items))) items))
  to)

(define flexvector-copy!
  (case-lambda
    ((to at from) (flexvector-copy! to at from 0 (flexvector-length from)))
    ((to at from start) (flexvector-copy! to at from start (flexvector-length from)))
    ((to at from start end) (copy-slice! to at from start end #f))))
