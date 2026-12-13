;;> Immutable double-ended queues, using the published two-stream banker's
;;> deque with memoized lazy rotations. End additions, removals and accesses
;;> are amortized constant time; an individual operation can force a linear
;;> rotation. Length, emptiness and reversal are constant time.
;;> Constructors and transformations evaluate user callbacks eagerly.
;;> List conversions copy the list spine; elements themselves are shared.
;;;  Copyright (c) 2015  Shiro Kawai  <shiro@acm.org>
;;;  Copyright (c) 2022 Wolfgang Corcoran-Mathe <wcm@sigwinch.xyz>
;;;
;;;  Permission is hereby granted, free of charge, to any person
;;;  obtaining a copy of this software and associated documentation files
;;;  (the "Software"), to deal in the Software without restriction,
;;;  including without limitation the rights to use, copy, modify, merge,
;;;  publish, distribute, sublicense, and/or sell copies of the Software,
;;;  and to permit persons to whom the Software is furnished to do so,
;;;  subject to the following conditions:
;;;
;;;  The above copyright notice and this permission notice shall be
;;;  included in all copies or substantial portions of the Software.</p>
;;;
;;;  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
;;;  EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
;;;  MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
;;;  NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS
;;;  BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
;;;  ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
;;;  CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
;;;  SOFTWARE
;;;

;; This implements banker's deque as described in
;; Chris Okasaki's Purely Functional Data Structures.
;; It provides amortized O(1) basic operations.
;; Original two-list version written by Shiro Kawai.
;; Stream version by Wolfgang Corcoran-Mathe.

(define-library (srfi 134)
  (export ideque ideque-tabulate ideque-unfold ideque-unfold-right
          ideque? ideque-empty? ideque= ideque-any ideque-every
          ideque-front ideque-back ideque-add-front ideque-add-back
          ideque-remove-front ideque-remove-back
          ideque-ref ideque-take ideque-take-right ideque-drop ideque-drop-right
          ideque-split-at ideque-length ideque-append ideque-reverse
          ideque-count ideque-zip ideque-map ideque-filter-map
          ideque-for-each ideque-for-each-right ideque-fold ideque-fold-right
          ideque-append-map ideque-filter ideque-remove ideque-partition
          ideque-find ideque-find-right ideque-take-while ideque-take-while-right
          ideque-drop-while ideque-drop-while-right ideque-span ideque-break
          list->ideque ideque->list generator->ideque ideque->generator)
  (import (scheme base) (scheme case-lambda) (srfi 41)
          (only (srfi 1) any)
          (only (srfi 158) generator->list))
  (begin
;;;; ideque type

(define-record-type <ideque> (%make-dq lenf f lenr r) ideque?
  (lenf dq-lenf)  ; length of front chain
  (f    dq-f)     ; front chain
  (lenr dq-lenr)  ; length of rear chain
  (r    dq-r))    ; rear chain

;; We use a singleton for empty deque
(define *empty* (%make-dq 0 stream-null 0 stream-null))

;; Common type checker
(define (%check-ideque x)
  (unless (ideque? x)
    (error "ideque expected, but got:" x)))

;; Internal constructor.  Returns a new ideque, with balancing 'front' and
;; 'rear' chains.

;; Front/back stream length differential factor.
(define stream-length-factor 3)

(define (make-deque lenf f lenr r)
  (cond ((> lenf (+ (* lenr stream-length-factor) 1))
         (let* ((i (quotient (+ lenf lenr) 2))
                (j (- (+ lenf lenr) i))
                (f. (stream-take i f))
                (r. (stream-append
                     r
                     (stream-reverse (stream-drop i f)))))
           (%make-dq i f. j r.)))
        ((> lenr (+ (* lenf stream-length-factor) 1))
         (let* ((j (quotient (+ lenf lenr) 2))
                (i (- (+ lenf lenr) j))
                (r. (stream-take j r))
                (f. (stream-append
                     f
                     (stream-reverse (stream-drop j r)))))
           (%make-dq i f. j r.)))
        (else (%make-dq lenf f lenr r))))

;;;; Basic operations

(define (ideque-empty? dq)
  (%check-ideque dq)
  (and (zero? (dq-lenf dq))
       (zero? (dq-lenr dq))))

(define (ideque-add-front dq x)
  (%check-ideque dq)
  (make-deque (+ (dq-lenf dq) 1)
              (stream-cons x (dq-f dq))
              (dq-lenr dq)
              (dq-r dq)))

(define (ideque-front dq)
  (%check-ideque dq)
  (if (zero? (dq-lenf dq))
      (if (zero? (dq-lenr dq))
          (error "Empty deque:" dq)
          (stream-car (dq-r dq)))
      (stream-car (dq-f dq))))

(define (ideque-remove-front dq)
  (%check-ideque dq)
  (if (zero? (dq-lenf dq))
      (if (zero? (dq-lenr dq))
          (error "Empty deque:" dq)
          *empty*)
      (make-deque (- (dq-lenf dq) 1)
                  (stream-cdr (dq-f dq))
                  (dq-lenr dq)
                  (dq-r dq))))

(define (ideque-add-back dq x)
  (%check-ideque dq)
  (make-deque (dq-lenf dq)
              (dq-f dq)
              (+ (dq-lenr dq) 1)
              (stream-cons x (dq-r dq))))

(define (ideque-back dq)
  (%check-ideque dq)
  (if (zero? (dq-lenr dq))
      (if (zero? (dq-lenf dq))
          (error "Empty deque:" dq)
          (stream-car (dq-f dq)))
      (stream-car (dq-r dq))))

(define (ideque-remove-back dq)
  (%check-ideque dq)
  (if (zero? (dq-lenr dq))
      (if (zero? (dq-lenf dq))
          (error "Empty deque:" dq)
          *empty*)
      (make-deque (dq-lenf dq)
                  (dq-f dq)
                  (- (dq-lenr dq) 1)
                  (stream-cdr (dq-r dq)))))

(define (ideque-reverse dq)
  (%check-ideque dq)
  (if (ideque-empty? dq)
      *empty*
      (%make-dq (dq-lenr dq) (dq-r dq) (dq-lenf dq) (dq-f dq))))


;; All user callbacks are evaluated by the calling operation, not hidden
;; in a delayed stream. Only structural rebalancing is suspended.

(define (ideque . args)
  (list->ideque args))

(define (ideque-tabulate n proc)
  (unless (and (exact-integer? n) (>= n 0))
    (error "ideque-tabulate: expected nonnegative exact count" n))
  (let loop ((i 0) (out '()))
    (if (= i n)
        (list->ideque (reverse out))
        (loop (+ i 1) (cons (proc i) out)))))

(define (ideque-unfold stop? mapper successor seed)
  (let loop ((state seed) (out '()))
    (if (stop? state)
        (list->ideque (reverse out))
        (let* ((item (mapper state)) (next (successor state)))
          (loop next (cons item out))))))

(define (ideque-unfold-right stop? mapper successor seed)
  (ideque-reverse (ideque-unfold stop? mapper successor seed)))

(define (ideque-length dq)
  (%check-ideque dq)
  (+ (dq-lenf dq) (dq-lenr dq)))

(define (%check-length dq n)
  (unless (and (exact-integer? n) (<= 0 n (ideque-length dq)))
    (error "ideque: index/count out of range" n)))

(define (ideque-ref dq n)
  (%check-length dq n)
  (let ((len (ideque-length dq)))
    (cond ((= n len) (error "ideque-ref: index out of range" n))
          ((< n (dq-lenf dq)) (stream-ref (dq-f dq) n))
          (else (stream-ref (dq-r dq) (- len n 1))))))

;; These split the balanced streams without copying unrelated elements.
(define (%ideque-take dq n)
  (let ((lenf (dq-lenf dq)) (lenr (dq-lenr dq)))
    (if (<= n lenf)
        (make-deque n (stream-take n (dq-f dq)) 0 stream-null)
        (let ((keep (- n lenf)))
          (make-deque lenf (dq-f dq)
                      keep (stream-drop (- lenr keep) (dq-r dq)))))))

(define (%ideque-drop dq n)
  (let ((lenf (dq-lenf dq)) (lenr (dq-lenr dq)))
    (if (<= n lenf)
        (make-deque (- lenf n) (stream-drop n (dq-f dq))
                    lenr (dq-r dq))
        (let ((keep (- lenr (- n lenf))))
          (make-deque 0 stream-null keep (stream-take keep (dq-r dq)))))))

(define (ideque-take dq n)
  (%check-length dq n)
  (cond ((zero? n) *empty*)
        ((= n (ideque-length dq)) dq)
        (else (%ideque-take dq n))))

(define (ideque-drop dq n)
  (%check-length dq n)
  (cond ((zero? n) dq)
        ((= n (ideque-length dq)) *empty*)
        (else (%ideque-drop dq n))))

(define (ideque-take-right dq n)
  (%check-length dq n)
  (ideque-drop dq (- (ideque-length dq) n)))

(define (ideque-drop-right dq n)
  (%check-length dq n)
  (ideque-take dq (- (ideque-length dq) n)))

(define (ideque-split-at dq n)
  (%check-length dq n)
  (values (ideque-take dq n) (ideque-drop dq n)))

(define (%binary= elt= a b)
  (and (= (ideque-length a) (ideque-length b))
       (let loop ((a a) (b b))
         (or (eq? a b) (ideque-empty? a)
             (and (elt= (ideque-front a) (ideque-front b))
                  (loop (ideque-remove-front a) (ideque-remove-front b)))))))

(define (ideque= elt= . dqs)
  (for-each %check-ideque dqs)
  (let loop ((dqs dqs))
    (or (null? dqs) (null? (cdr dqs))
        (and (%binary= elt= (car dqs) (cadr dqs))
             (loop (cdr dqs))))))

(define (ideque-for-each proc dq)
  (%check-ideque dq)
  (let loop ((rest dq))
    (unless (ideque-empty? rest)
      (proc (ideque-front rest))
      (loop (ideque-remove-front rest)))))

(define (ideque-for-each-right proc dq)
  (ideque-for-each proc (ideque-reverse dq)))

(define (ideque-fold proc nil dq)
  (%check-ideque dq)
  (let loop ((rest dq) (acc nil))
    (if (ideque-empty? rest)
        acc
        (let ((next (proc (ideque-front rest) acc)))
          (loop (ideque-remove-front rest) next)))))

(define (ideque-fold-right proc nil dq)
  (ideque-fold proc nil (ideque-reverse dq)))

(define (ideque-append . dqs)
  (for-each %check-ideque dqs)
  (cond ((null? dqs) *empty*)
        ((null? (cdr dqs)) (car dqs))
        (else
         (let loop ((dqs dqs) (out '()))
           (if (null? dqs)
               (list->ideque (reverse out))
               (loop (cdr dqs) (ideque-fold cons out (car dqs))))))))

(define (ideque-count pred dq)
  (ideque-fold (lambda (item n) (if (pred item) (+ n 1) n)) 0 dq))

;; Do not materialize all input deques: stop at the shortest one.
(define (ideque-zip dq . dqs)
  (let ((inputs (cons dq dqs)))
    (for-each %check-ideque inputs)
    (let loop ((rest inputs) (out '()))
      (if (any ideque-empty? rest)
          (list->ideque (reverse out))
          (loop (map ideque-remove-front rest)
                (cons (map ideque-front rest) out))))))

(define (ideque-map proc dq)
  (list->ideque
   (reverse (ideque-fold (lambda (item out) (cons (proc item) out)) '() dq))))

(define (ideque-filter-map proc dq)
  (list->ideque
   (reverse
    (ideque-fold
     (lambda (item out)
       (let ((value (proc item)))
         (if value (cons value out) out)))
     '() dq))))

(define (ideque-filter pred dq)
  (list->ideque
   (reverse (ideque-fold (lambda (item out) (if (pred item) (cons item out) out))
                         '() dq))))

(define (ideque-remove pred dq)
  (ideque-filter (lambda (item) (not (pred item))) dq))

(define (ideque-partition pred dq)
  (let ((yes '()) (no '()))
    (ideque-for-each
     (lambda (item)
       (if (pred item) (set! yes (cons item yes)) (set! no (cons item no))))
     dq)
    (values (list->ideque (reverse yes)) (list->ideque (reverse no)))))

(define (ideque-append-map proc dq)
  (list->ideque
   (reverse
    (ideque-fold
     (lambda (item out)
       (let loop ((items (proc item)) (out out))
         (cond ((null? items) out)
               ((pair? items) (loop (cdr items) (cons (car items) out)))
               (else (error "ideque-append-map: expected proper list")))))
     '() dq))))

(define (ideque-any pred dq)
  (%check-ideque dq)
  (let loop ((rest dq))
    (if (ideque-empty? rest) #f
        (let ((value (pred (ideque-front rest))))
          (if value value (loop (ideque-remove-front rest)))))))

(define (ideque-every pred dq)
  (%check-ideque dq)
  (let loop ((rest dq) (last #t))
    (if (ideque-empty? rest) last
        (let ((value (pred (ideque-front rest))))
          (if value (loop (ideque-remove-front rest) value) #f)))))

(define (%find pred dq failure)
  (%check-ideque dq)
  (let loop ((rest dq))
    (if (ideque-empty? rest)
        (failure)
        (let ((item (ideque-front rest)))
          (if (pred item) item (loop (ideque-remove-front rest)))))))

(define ideque-find
  (case-lambda ((pred dq) (%find pred dq (lambda () #f)))
               ((pred dq failure) (%find pred dq failure))))

(define ideque-find-right
  (case-lambda ((pred dq) (%find pred (ideque-reverse dq) (lambda () #f)))
               ((pred dq failure) (%find pred (ideque-reverse dq) failure))))

;; Evaluate each predicate at most once in FIFO order. No second predicate
;; traversal to calculate the split.
(define (ideque-span pred dq)
  (%check-ideque dq)
  (let loop ((rest dq) (n 0))
    (if (or (ideque-empty? rest) (not (pred (ideque-front rest))))
        (values (ideque-take dq n) rest)
        (loop (ideque-remove-front rest) (+ n 1)))))

(define (ideque-break pred dq)
  (ideque-span (lambda (item) (not (pred item))) dq))

(define (ideque-take-while pred dq)
  (let-values (((head tail) (ideque-span pred dq))) head))

(define (ideque-drop-while pred dq)
  (let-values (((head tail) (ideque-span pred dq))) tail))

(define (ideque-take-while-right pred dq)
  (ideque-reverse (ideque-take-while pred (ideque-reverse dq))))

(define (ideque-drop-while-right pred dq)
  (ideque-reverse (ideque-drop-while pred (ideque-reverse dq))))

(define (ideque->list dq)
  (%check-ideque dq)
  (append (stream->list (dq-f dq))
          (stream->list (stream-reverse (dq-r dq)))))

;; Never retain a caller-owned mutable list as a lazy stream source.
(define (list->ideque lis)
  (let ((n (length lis)))
    (if (zero? n) *empty*
        (make-deque n (list->stream (list-copy lis)) 0 stream-null))))

(define (generator->ideque gen)
  (list->ideque (generator->list gen)))

(define (ideque->generator dq)
  (%check-ideque dq)
  (lambda ()
    (if (ideque-empty? dq) (eof-object)
        (let ((item (ideque-front dq)))
          (set! dq (if (eof-object? item) *empty* (ideque-remove-front dq)))
          item))))

  ))
