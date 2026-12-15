(import (scheme base) (srfi 64) (scheme vector f64) (scheme vector u32))

(test-begin "counted vector loops")

(define (loopopt-read v n)
  (let loop ((i 0) (sum 0.0))
    (if (= i n) (vector i sum)
        (loop (+ i 1) (+ sum (f64vector-ref v i))))))

(define (loopopt-write v n value)
  (do ((i 0 (+ i 1))) ((>= i n) i)
    (u32vector-set! v i value)))

(test-equal #(3 6.0) (loopopt-read (f64vector 1.0 2.0 3.0) 3))
(test-equal #(3 6.0) (loopopt-read (f64vector 1.0 2.0 3.0) 3.0))
(test-equal #(0 0.0) (loopopt-read #f 0))
(test-error TypeError (loopopt-read #(1 2) 1))
(test-error IndexError (loopopt-read (f64vector 1.0) 2))

(let ((v (u32vector 1 2 3)))
  (test-equal 3 (loopopt-write v 3 9))
  (test-equal '(9 9 9) (u32vector->list v))
  (test-error IndexError (loopopt-write v 4 8))
  (test-equal '(8 8 8) (u32vector->list v))
  (test-error TypeError (loopopt-write v 1 #t)))

(define (loopopt-decrease v)
  (do ((i 0 (- i 1))) ((= i -2) 0)
    (f64vector-ref v i)))
(test-error ValueError (loopopt-decrease (f64vector 1.0 2.0)))

(define (loopopt-assigned-bound v n)
  (let loop ((i 0) (sum 0.0))
    (if (>= i n) sum
        (begin
          (set! n (- n 1))
          (loop (+ i 1) (+ sum (f64vector-ref v i)))))))
(test-equal 3.0 (loopopt-assigned-bound (f64vector 1.0 2.0 3.0 4.0) 4))

(define (loopopt-affine v n)
  (do ((i 0 (+ i 1)) (sum 0.0 (+ sum (f64vector-ref v (+ (* i 2) 1)))))
      ((= i n) sum)))
(test-equal 3.0 (loopopt-affine (f64vector 0.0 1.0 0.0 2.0) 2))
(test-equal 3.0 (loopopt-affine (f64vector 0.0 1.0 0.0 2.0) 2.0))
(test-error IndexError (loopopt-affine (f64vector 0.0 1.0) 2))

(define (loopopt-ramp v n)
  (do ((i 0 (+ i 1))) ((= i n) v)
    (f64vector-set! v (+ i 1) (+ i 0.5))))
(test-equal '(0.0 0.5 1.5) (f64vector->list (loopopt-ramp (f64vector 0.0 0.0 0.0) 2)))

(define (loopopt-overflow v n)
  (do ((i 0 (+ i 1))) ((= i n) v)
    (u32vector-set! v i (+ i 4294967295))))
(let ((v (u32vector 1 2)))
  (test-error TypeError (loopopt-overflow v 2))
  (test-equal '(4294967295 2) (u32vector->list v)))

(test-end "counted vector loops")
