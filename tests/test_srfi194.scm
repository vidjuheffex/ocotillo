;;; SPDX-FileCopyrightText: 2020 John Cowan
;;; SPDX-FileCopyrightText: 2020 Arvydas Silanskas
;;; SPDX-FileCopyrightText: 2024 Bradley J Lucier
;;; SPDX-License-Identifier: MIT

;;; NOTE: for zipf tests data can be exported, this can be enabled by uncommenting appropriate lines.

(import (scheme base) (srfi 133))
(import
  (scheme inexact)
  (scheme complex)
  (scheme cxr)
  (scheme file)
  (scheme write)
  (srfi 1)
  (srfi 27)
  (srfi 194))

(cond-expand
  ((library (srfi 158)) (import (srfi 158)))
  ((library (srfi 121)) (import (srfi 121))))

(cond-expand
  (chibi (begin
           (import (except (chibi test) test-equal))
           (define-syntax test-equal
             (syntax-rules ()
               ((_ args ...) (test args ...))))
           (define-syntax test-approximate
             (syntax-rules ()
               ((_ target value max-delta)
                (test-assert (and (<= value (+ target max-delta))
                                  (>= value (- target max-delta)))))))))
  (else (import (srfi 64))))

;;; syntax just we can plop it at top and still allow internal `define`s
(define-syntax reset-source!
  (syntax-rules ()
    ((_)
     (define _ (random-source-pseudo-randomize! (current-random-source) 0 0)))))

(define (reset-source!*)
  (random-source-pseudo-randomize! (current-random-source) 0 0))

(test-begin "srfi-194")

(test-group "Test clamp real number"
            (reset-source!)
            (test-equal 10.0 (clamp-real-number 5.0 10.0 11))
            (test-equal 5.0 (clamp-real-number 5.0 10.0 2.0))
            (test-equal 7.5 (clamp-real-number 5.0 10.0 7.5)))

(test-group "Test with-random-source basic syntax"
            (reset-source!)
            (with-random-source default-random-source
                                (lambda () (make-random-integer-generator 0 10))))

;;; testing random source, which is implementation specific
(cond-expand
  (gauche
    (import
      (gauche base)
      (math mt-random))
    (test-group "Test with-random-source"
                (reset-source!)
                ;; create and consume generators that are made with different source
                ;; with various order, and check that order doesn't change the outcome
                (define (test-multiple-sources gen1-maker gen1-expect
                                               gen2-maker gen2-expect)

                  ;;create gen1, consume gen1, create gen2, consume gen2
                  (let ((gen1 (gen1-maker)))
                   (test-equal (generator->list gen1) gen1-expect)
                   (let ((gen2 (gen2-maker)))
                    (test-equal (generator->list gen2) gen2-expect)))

                  ;; create gen1, create gen2, consume gen1, consume gen2
                  (let ((gen1 (gen1-maker))
                        (gen2 (gen2-maker)))
                    (test-equal (generator->list gen1) gen1-expect)
                    (test-equal (generator->list gen2) gen2-expect)))

                (define multiple-sources-testcase
                  (list (lambda ()
                          (gtake (with-random-source
                                   (make <mersenne-twister> :seed 0)
                                   (lambda () (make-random-integer-generator 0 10)))
                                 5))
                        '(5 5 7 8 6)
                        (lambda ()
                          (gtake (with-random-source
                                   (make <mersenne-twister> :seed 1)
                                   (lambda () (make-random-integer-generator 0 10)))
                                 5))
                        '(4 9 7 9 0)))
                (apply test-multiple-sources multiple-sources-testcase)))
  (else
   #f))

(test-group "Test make-random-source-generator"
            (reset-source!)
            (define (make-numbers src-gen)
              (define gen1 (with-random-source (src-gen) (lambda () (make-random-integer-generator 0 100))))
              (define gen2 (with-random-source (src-gen) (lambda () (make-random-real-generator 0. 100.))))
              (generator->list
                (gappend
                  (gtake gen1 10)
                  (gtake gen2 10))))

            (test-equal
              (make-numbers (make-random-source-generator 0))
              (make-numbers (make-random-source-generator 0)))
            (test-assert
              (not (equal? (make-numbers (make-random-source-generator 0))
                           (make-numbers (make-random-source-generator 1))))))

(test-group "Random generator bounds"
  (with-random-source (make-random-source)
    (lambda ()
      (define ints (make-random-integer-generator -10 10))
      (define reals (make-random-real-generator 1.0 2.0))
      (do ((i 0 (+ i 1))) ((= i 50))
        (test-assert (<= -10 (ints) 9))
        (test-assert (<= 1.0 (reals) 2.0))))))
(test-group "Distribution constructors"
  (test-equal 0 ((make-binomial-generator 20 0)))
  (test-equal 20 ((make-binomial-generator 20 1)))
  (test-assert (<= 1 ((make-zipf-generator 30)) 30))
  (test-assert (integer? ((make-poisson-generator 45.0))))
  (test-assert (real? ((make-normal-generator 0.0 1.0))))
  (test-equal 3 (vector-length ((make-sphere-generator 2))))
  (test-equal 3 (vector-length ((make-ball-generator 3))))
  (test-equal 2 (vector-length ((make-ellipsoid-generator '#(1.0 2.0))))))
(test-end "srfi-194")
