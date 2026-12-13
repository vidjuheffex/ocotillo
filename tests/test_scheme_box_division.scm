(import (scheme base) (scheme eval) (scheme box) (scheme division) (srfi 64))

(test-begin "scheme-box")
(test-assert "fresh box identity" (not (eq? (box 1) (box 1))))
(define original-box (box '(before)))
(define box-alias original-box)
(test-assert "box predicate" (box? original-box))
(test-assert "box is distinct from vector and pair"
  (and (not (vector? original-box)) (not (pair? original-box))))
(test-equal "box initial contents" '(before) (unbox original-box))
(set-box! box-alias '(after))
(test-equal "box mutation visible through alias" '(after) (unbox original-box))
(test-equal "set-box! returns unspecified false value" #f (set-box! original-box 9))
(test-equal "box updated" 9 (unbox original-box))
(test-equal "only box import modifier" 12
  ((eval 'unbox (environment '(only (scheme box) unbox))) (box 12)))
(test-equal "prefixed box import modifier" 13
  ((eval 'b:unbox (environment '(prefix (only (scheme box) unbox) b:))) (box 13)))
(test-equal "renamed box import modifier" 14
  ((eval 'read-box (environment '(rename (only (scheme box) unbox) (unbox read-box)))) (box 14)))
(test-equal "except box import modifier" #t
  ((eval 'box? (environment '(except (scheme box) unbox))) (box 1)))
(test-error "unbox rejects non-box" #t (unbox '#(1)))
(test-error "set-box! rejects non-box" #t (set-box! '(1) 2))
(test-end "scheme-box")

(test-begin "scheme-division")
(test-assert "floor canonical quotient binding"
  (eq? floor-quotient (eval 'floor-quotient (environment '(only (scheme base) floor-quotient)))))
(test-assert "floor canonical slash binding"
  (eq? floor/ (eval 'floor/ (environment '(only (scheme base) floor/)))))
(test-assert "truncate canonical remainder binding"
  (eq? truncate-remainder (eval 'truncate-remainder (environment '(only (scheme base) truncate-remainder)))))
(test-equal "all six family results for negative divisor"
  '((-3 -2) (-2 1) (-2 1) (-2 1) (-2 1) (-2 1))
  (list (call-with-values (lambda () (floor/ 7 -3)) list)
        (call-with-values (lambda () (ceiling/ 7 -3)) list)
        (call-with-values (lambda () (truncate/ 7 -3)) list)
        (call-with-values (lambda () (round/ 7 -3)) list)
        (call-with-values (lambda () (euclidean/ 7 -3)) list)
        (call-with-values (lambda () (balanced/ 7 -3)) list)))
(test-equal "negative numerator and divisor sign conventions"
  '((-3 2) (-2 -1) (-2 -1) (-2 -1) (3 2) (2 -1))
  (list (call-with-values (lambda () (floor/ -7 3)) list)
        (call-with-values (lambda () (ceiling/ -7 3)) list)
        (call-with-values (lambda () (truncate/ -7 3)) list)
        (call-with-values (lambda () (round/ -7 3)) list)
        (call-with-values (lambda () (euclidean/ -7 -3)) list)
        (call-with-values (lambda () (balanced/ -7 -3)) list)))
(test-equal "only division import modifier" 3
  ((eval 'ceiling-quotient (environment '(only (scheme division) ceiling-quotient))) 7 3))
(test-equal "prefix division import modifier" 3
  ((eval 'd:euclidean-quotient (environment '(prefix
    (only (scheme division) euclidean-quotient) d:))) -7 -3))
(test-equal "rename division import modifier" 3
  ((eval 'cq (environment '(rename (only (scheme division) ceiling-quotient)
    (ceiling-quotient cq)))) 5 2))
(test-equal "except division import modifier" 3
  ((eval 'balanced-quotient (environment '(except (scheme division) round/))) 5 2))
(test-error "except removes division export" #t
  (eval 'round/ (environment '(except (scheme division) round/))))
(test-equal "round ties to even quotient" '(2 4 -2 -4)
  (list (round-quotient 5 2) (round-quotient 7 2)
        (round-quotient -5 2) (round-quotient -7 2)))
(test-equal "balanced boundary ties obey its half-open range" '(3 4 -2 -3)
  (list (balanced-quotient 5 2) (balanced-quotient 7 2)
        (balanced-quotient -5 2) (balanced-quotient -7 2)))
(test-equal "balanced ties obey half-open range with negative divisors" '(-3 2)
  (list (balanced-quotient 5 -2) (balanced-quotient -5 -2)))
(test-equal "euclidean remainder is nonnegative with either divisor sign"
  '(2 1) (list (euclidean-remainder -7 3) (euclidean-remainder 7 -3)))
(test-equal "balanced remainder range at odd and even divisors"
  '(-1 -2 1 0) (list (balanced-remainder 5 3) (balanced-remainder 6 4)
                      (balanced-remainder -5 3) (balanced-remainder 8 4)))
(test-equal "balanced quotient preserves identity across signs" '(-3 2 5)
  (list (balanced-quotient 5 -2) (balanced-quotient -5 -2)
        (balanced-quotient 5 1)))
(test-equal "exact operands preserve exactness" '(3 -1)
  (call-with-values (lambda () (ceiling/ 5 2)) list))
(test-assert "exact zero is not made inexact by an inexact divisor"
  (and (exact? (floor-quotient 0 2.0))
       (exact? (floor-remainder 0 2.0))
       (exact? (ceiling-quotient 0 2.0))
       (exact? (truncate-remainder 0 2.0))
       (exact? (round-quotient 0 2.0))
       (exact? (euclidean-remainder 0 2.0))
       (exact? (balanced-quotient 0 2.0))))
(test-assert "nonzero result inherits inexactness from divisor"
  (inexact? (floor-quotient 3 2.0)))
(test-assert "inexact operands yield inexact results"
  (call-with-values (lambda () (euclidean/ -7.0 3))
    (lambda (q r) (and (inexact? q) (inexact? r) (= q -3.0) (= r 2.0)))))
(test-equal "all quotient/remainder procedures satisfy identity" '(17 17 17 17 17 17)
  (list (+ (* 5 (floor-quotient 17 5)) (floor-remainder 17 5))
        (+ (* 5 (ceiling-quotient 17 5)) (ceiling-remainder 17 5))
        (+ (* 5 (truncate-quotient 17 5)) (truncate-remainder 17 5))
        (+ (* 5 (round-quotient 17 5)) (round-remainder 17 5))
        (+ (* 5 (euclidean-quotient 17 5)) (euclidean-remainder 17 5))
        (+ (* 5 (balanced-quotient 17 5)) (balanced-remainder 17 5))))
(test-error "division rejects non-integer" #t (ceiling/ 3/2 1))
(test-error "division rejects non-real complex" #t (balanced-quotient 1+2i 2))
(test-error "division rejects zero denominator" #t (ceiling/ 1 0))
(test-error "division zero denominator on quotient procedure" #t (round-quotient 1 0))
(test-error "division zero denominator on remainder procedure" #t (euclidean-remainder 1 0))
(test-equal "very large exact integer division" (+ (expt 2 200) 1)
  (balanced-quotient (+ (expt 2 201) 1) 2))
(test-error "division facade excludes base-only exports" #t
  (eval 'make-vector (environment '(scheme division))))
(test-error "box facade excludes base-only exports" #t
  (eval 'make-vector (environment '(scheme box))))
(test-end "scheme-division")

(test-begin "canonical box and division SRFI bindings")
(test-assert "box shares SRFI 111 binding"
  (eq? box (eval 'box (environment '(only (srfi 111) box)))))
(test-assert "box? shares SRFI 111 binding"
  (eq? box? (eval 'box? (environment '(only (srfi 111) box?)))))
(test-assert "unbox shares SRFI 111 binding"
  (eq? unbox (eval 'unbox (environment '(only (srfi 111) unbox)))))
(test-assert "set-box! shares SRFI 111 binding"
  (eq? set-box! (eval 'set-box! (environment '(only (srfi 111) set-box!)))))
(test-assert "floor/ shares SRFI 141 binding"
  (eq? floor/ (eval 'floor/ (environment '(only (srfi 141) floor/)))))
(test-assert "floor-quotient shares SRFI 141 binding"
  (eq? floor-quotient (eval 'floor-quotient (environment '(only (srfi 141) floor-quotient)))))
(test-assert "floor-remainder shares SRFI 141 binding"
  (eq? floor-remainder (eval 'floor-remainder (environment '(only (srfi 141) floor-remainder)))))
(test-assert "ceiling/ shares SRFI 141 binding"
  (eq? ceiling/ (eval 'ceiling/ (environment '(only (srfi 141) ceiling/)))))
(test-assert "ceiling-quotient shares SRFI 141 binding"
  (eq? ceiling-quotient (eval 'ceiling-quotient (environment '(only (srfi 141) ceiling-quotient)))))
(test-assert "ceiling-remainder shares SRFI 141 binding"
  (eq? ceiling-remainder (eval 'ceiling-remainder (environment '(only (srfi 141) ceiling-remainder)))))
(test-assert "truncate/ shares SRFI 141 binding"
  (eq? truncate/ (eval 'truncate/ (environment '(only (srfi 141) truncate/)))))
(test-assert "truncate-quotient shares SRFI 141 binding"
  (eq? truncate-quotient (eval 'truncate-quotient (environment '(only (srfi 141) truncate-quotient)))))
(test-assert "truncate-remainder shares SRFI 141 binding"
  (eq? truncate-remainder (eval 'truncate-remainder (environment '(only (srfi 141) truncate-remainder)))))
(test-assert "round/ shares SRFI 141 binding"
  (eq? round/ (eval 'round/ (environment '(only (srfi 141) round/)))))
(test-assert "round-quotient shares SRFI 141 binding"
  (eq? round-quotient (eval 'round-quotient (environment '(only (srfi 141) round-quotient)))))
(test-assert "round-remainder shares SRFI 141 binding"
  (eq? round-remainder (eval 'round-remainder (environment '(only (srfi 141) round-remainder)))))
(test-assert "euclidean/ shares SRFI 141 binding"
  (eq? euclidean/ (eval 'euclidean/ (environment '(only (srfi 141) euclidean/)))))
(test-assert "euclidean-quotient shares SRFI 141 binding"
  (eq? euclidean-quotient (eval 'euclidean-quotient (environment '(only (srfi 141) euclidean-quotient)))))
(test-assert "euclidean-remainder shares SRFI 141 binding"
  (eq? euclidean-remainder (eval 'euclidean-remainder (environment '(only (srfi 141) euclidean-remainder)))))
(test-assert "balanced/ shares SRFI 141 binding"
  (eq? balanced/ (eval 'balanced/ (environment '(only (srfi 141) balanced/)))))
(test-assert "balanced-quotient shares SRFI 141 binding"
  (eq? balanced-quotient (eval 'balanced-quotient (environment '(only (srfi 141) balanced-quotient)))))
(test-assert "balanced-remainder shares SRFI 141 binding"
  (eq? balanced-remainder (eval 'balanced-remainder (environment '(only (srfi 141) balanced-remainder)))))
(test-equal 42 ((eval 'unbox (environment '(srfi 111))) (box 42)))
(test-end "canonical box and division SRFI bindings")
