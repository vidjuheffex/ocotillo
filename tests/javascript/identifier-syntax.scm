(import (scheme base)
        (rename (srfi 211 identifier-syntax) (identifier-syntax place))
        (rename (only (scheme base) set!) (set! assign!)))

(define slot (vector 20))
(define-syntax count
  (place (_ (vector-ref slot 0))
         ((assign! _ value) (vector-set! slot 0 value))))
(define-syntax add (place +))

(let ((slot (vector 100)))
  (assign! count (add count 22))
  (and (= (vector-ref slot 0) 100)
       (= (let ((count 7)) count) 7)
       count))
