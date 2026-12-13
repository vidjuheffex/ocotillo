(import (scheme base)
        (scheme eval)
        (scheme generator)
        (scheme list-queue)
        (scheme bytevector)
        (only (scheme generator) make-range-generator generator->list)
        (prefix (scheme list-queue) queue-)
        (rename (only (scheme bytevector) bytevector-copy!) (bytevector-copy! copy-bytes!))
        (scheme vector u8)
        (srfi 64))

(test-begin "adopted generator, list-queue, and bytevector")

(test-group "generator facade"
  (test-equal '(4 5 6) (generator->list (make-range-generator 4 7)))
  (test-equal '(1 2) (generator->list (make-range-generator 1 3)))
  (test-equal '(a b) (generator->list (gmap (lambda (x) x) (list->generator '(a b)))))
  (test-equal '(10 20) (generator->list (bytevector->generator #u8(10 20))))
  (test-assert (procedure? make-coroutine-generator)))

(test-group "list-queue"
  (let ((q (queue-list-queue 'b 'c)))
    (test-assert (queue-list-queue? q))
    (list-queue-add-front! q 'a)
    (list-queue-add-back! q 'd)
    (test-equal '(a b c d) (list-queue-list q))
    (test-equal 'a (list-queue-front q))
    (test-equal 'd (list-queue-back q))
    (test-equal 'a (list-queue-remove-front! q))
    (test-equal 'd (list-queue-remove-back! q))
    (test-equal '(b c) (list-queue-list q))
    (test-equal '(2 1 0) (list-queue-list (list-queue-unfold (lambda (n) (= n 3)) values (lambda (n) (+ n 1)) 0)))
    (test-equal '(0 1 2) (list-queue-list (list-queue-unfold-right (lambda (n) (= n 3)) values (lambda (n) (+ n 1)) 0)))
    (test-equal '(0 1 2 b c) (list-queue-list (list-queue-append (list-queue 0 1 2) q)))
    (let ((left (list-queue 1 2)) (right (list-queue 3)))
      (test-equal '(1 2 3) (list-queue-list (list-queue-append! left right)))
      (test-assert (list-queue-empty? right)))
    (test-equal '(b c) (list-queue-list (list-queue-copy q)))
    (test-equal 2 (call-with-values (lambda () (list-queue-first-last q)) (lambda (a b) (+ (if (pair? a) 1 0) (if (pair? b) 1 0)))))
    ;; The list representation is deliberately shared with its queue.
    (set-car! (list-queue-list q) 'changed)
    (test-equal 'changed (list-queue-front q))
    (list-queue-map! (lambda (x) x) q)
    (test-equal '(changed c) (list-queue-list q)))
  (let* ((shared '(1 2 3)) (q (make-list-queue shared)))
    (test-assert (eq? shared (list-queue-list q)))
    (test-equal '(1 2 3) (list-queue-remove-all! q))
    (test-assert (list-queue-empty? q))
    (test-assert "front of empty queue raises" (guard (condition (else #t)) (list-queue-front q) #f))
    (test-assert "back removal from empty queue raises" (guard (condition (else #t)) (list-queue-remove-back! q) #f))
    (list-queue-set-list! q '(4 5))
    (test-equal '(4 5) (list-queue-list q))
    (list-queue-add-back! q 6)
    (test-equal '(4 5 6) (list-queue-list q)))
  (let* ((source (list-queue 'a 'b))
         (ends (call-with-values (lambda () (list-queue-first-last source)) list))
         (q (make-list-queue (list-queue-list source) (cadr ends))))
    (test-equal '(a b) (list-queue-list q))
    (test-assert (call-with-values
                  (lambda () (list-queue-first-last q))
                  (lambda (first last) (and (eq? first (car ends)) (eq? last (cadr ends))))))))

(test-group "bytevector facade"
  (let ((bv (make-bytevector 48 0)))
    (test-assert (bytevector? bv))
    (test-assert (u8vector? bv))
    (bytevector-s8-set! bv 0 -128)
    (test-equal -128 (bytevector-s8-ref bv 0))
    (bytevector-s8-set! bv 1 127)
    (test-equal 127 (bytevector-s8-ref bv 1))
    (bytevector-u16-set! bv 2 #x1234 (endianness big))
    (test-equal #x1234 (bytevector-u16-ref bv 2 (endianness big)))
    (bytevector-u16-native-set! bv 4 #x4321)
    (test-equal #x4321 (bytevector-u16-native-ref bv 4))
    (test-equal #x3412 (bytevector-u16-ref bv 2 (endianness little)))
    (bytevector-sint-set! bv 4 -2 (endianness little) 2)
    (test-equal -2 (bytevector-sint-ref bv 4 (endianness little) 2))
    (bytevector-u32-set! bv 8 #x12345678 (endianness little))
    (test-equal #x12345678 (bytevector-u32-ref bv 8 (endianness little)))
    (bytevector-u64-set! bv 16 #x123456789abcdef0 (endianness big))
    (test-equal #x123456789abcdef0 (bytevector-u64-ref bv 16 (endianness big)))
    (bytevector-ieee-single-set! bv 24 1.5 (endianness big))
    (test-equal 1.5 (bytevector-ieee-single-ref bv 24 (endianness big)))
    (bytevector-ieee-double-set! bv 0 2.25 (endianness little))
    (test-equal 2.25 (bytevector-ieee-double-ref bv 0 (endianness little)))
    (bytevector-u16-set! bv 2 #x1234 (endianness big))
    (copy-bytes! bv 28 bv 2 4)
    (test-equal #x12 (bytevector-u8-ref bv 28))
    (bytevector-u8-set! bv 34 1)
    (bytevector-u8-set! bv 35 2)
    (bytevector-copy! bv 35 bv 34 36)
    (test-equal 1 (bytevector-u8-ref bv 35))
    (test-equal 2 (bytevector-u8-ref bv 36))
    (bytevector-copy! bv 3 bv 2 5)
    (test-equal #x12 (bytevector-u8-ref bv 3))
    (test-equal '(18 18) (bytevector->u8-list (bytevector-copy bv 2 4)))
    (test-equal '(1 255) (bytevector->u8-list (u8-list->bytevector '(1 255))))
    (test-equal '(4660) (bytevector->uint-list (u8-list->bytevector '(18 52)) (endianness big) 2))
    (test-equal #u8(255 254) (sint-list->bytevector '(-2) (endianness big) 2))
    (test-equal #t (bytevector=? #u8(1 2) #u8(1 2)))
    (test-equal #t (bytevector? #u8(1 2)))
    (test-equal #t (u8vector? #u8(1 2)))
    (bytevector-u8-set! bv 40 99)
    (test-equal 99 (bytevector-u8-ref bv 40))
    (bytevector-fill! (make-bytevector 2) -1)
    (test-equal "hé" (utf16->string (string->utf16 "hé") 'big))
    (test-equal "hé" (utf32->string (string->utf32 "hé" 'little) 'little))
    (test-assert "wide access out of bounds raises"
                 (guard (condition (else #t))
                   (bytevector-u64-ref bv 42 (endianness big)) #f))
    (test-assert "unaligned native access raises"
                 (guard (condition (else #t)) (bytevector-u32-native-ref bv 2) #f))))

(test-end)

(test-begin "canonical queue and historical generator bindings")
(test-assert "make-list-queue shares SRFI 117 binding"
  (eq? make-list-queue (eval 'make-list-queue (environment '(only (srfi 117) make-list-queue)))))
(test-assert "list-queue shares SRFI 117 binding"
  (eq? list-queue (eval 'list-queue (environment '(only (srfi 117) list-queue)))))
(test-assert "list-queue-copy shares SRFI 117 binding"
  (eq? list-queue-copy (eval 'list-queue-copy (environment '(only (srfi 117) list-queue-copy)))))
(test-assert "list-queue-unfold shares SRFI 117 binding"
  (eq? list-queue-unfold (eval 'list-queue-unfold (environment '(only (srfi 117) list-queue-unfold)))))
(test-assert "list-queue-unfold-right shares SRFI 117 binding"
  (eq? list-queue-unfold-right (eval 'list-queue-unfold-right (environment '(only (srfi 117) list-queue-unfold-right)))))
(test-assert "list-queue? shares SRFI 117 binding"
  (eq? list-queue? (eval 'list-queue? (environment '(only (srfi 117) list-queue?)))))
(test-assert "list-queue-empty? shares SRFI 117 binding"
  (eq? list-queue-empty? (eval 'list-queue-empty? (environment '(only (srfi 117) list-queue-empty?)))))
(test-assert "list-queue-front shares SRFI 117 binding"
  (eq? list-queue-front (eval 'list-queue-front (environment '(only (srfi 117) list-queue-front)))))
(test-assert "list-queue-back shares SRFI 117 binding"
  (eq? list-queue-back (eval 'list-queue-back (environment '(only (srfi 117) list-queue-back)))))
(test-assert "list-queue-list shares SRFI 117 binding"
  (eq? list-queue-list (eval 'list-queue-list (environment '(only (srfi 117) list-queue-list)))))
(test-assert "list-queue-first-last shares SRFI 117 binding"
  (eq? list-queue-first-last (eval 'list-queue-first-last (environment '(only (srfi 117) list-queue-first-last)))))
(test-assert "list-queue-add-front! shares SRFI 117 binding"
  (eq? list-queue-add-front! (eval 'list-queue-add-front! (environment '(only (srfi 117) list-queue-add-front!)))))
(test-assert "list-queue-add-back! shares SRFI 117 binding"
  (eq? list-queue-add-back! (eval 'list-queue-add-back! (environment '(only (srfi 117) list-queue-add-back!)))))
(test-assert "list-queue-remove-front! shares SRFI 117 binding"
  (eq? list-queue-remove-front! (eval 'list-queue-remove-front! (environment '(only (srfi 117) list-queue-remove-front!)))))
(test-assert "list-queue-remove-back! shares SRFI 117 binding"
  (eq? list-queue-remove-back! (eval 'list-queue-remove-back! (environment '(only (srfi 117) list-queue-remove-back!)))))
(test-assert "list-queue-remove-all! shares SRFI 117 binding"
  (eq? list-queue-remove-all! (eval 'list-queue-remove-all! (environment '(only (srfi 117) list-queue-remove-all!)))))
(test-assert "list-queue-set-list! shares SRFI 117 binding"
  (eq? list-queue-set-list! (eval 'list-queue-set-list! (environment '(only (srfi 117) list-queue-set-list!)))))
(test-assert "list-queue-append shares SRFI 117 binding"
  (eq? list-queue-append (eval 'list-queue-append (environment '(only (srfi 117) list-queue-append)))))
(test-assert "list-queue-append! shares SRFI 117 binding"
  (eq? list-queue-append! (eval 'list-queue-append! (environment '(only (srfi 117) list-queue-append!)))))
(test-assert "list-queue-concatenate shares SRFI 117 binding"
  (eq? list-queue-concatenate (eval 'list-queue-concatenate (environment '(only (srfi 117) list-queue-concatenate)))))
(test-assert "list-queue-map shares SRFI 117 binding"
  (eq? list-queue-map (eval 'list-queue-map (environment '(only (srfi 117) list-queue-map)))))
(test-assert "list-queue-map! shares SRFI 117 binding"
  (eq? list-queue-map! (eval 'list-queue-map! (environment '(only (srfi 117) list-queue-map!)))))
(test-assert "list-queue-for-each shares SRFI 117 binding"
  (eq? list-queue-for-each (eval 'list-queue-for-each (environment '(only (srfi 117) list-queue-for-each)))))
(test-assert "generator shares SRFI 121 binding"
  (eq? generator (eval 'generator (environment '(only (srfi 121) generator)))))
(test-assert "make-iota-generator shares SRFI 121 binding"
  (eq? make-iota-generator (eval 'make-iota-generator (environment '(only (srfi 121) make-iota-generator)))))
(test-assert "make-range-generator shares SRFI 121 binding"
  (eq? make-range-generator (eval 'make-range-generator (environment '(only (srfi 121) make-range-generator)))))
(test-assert "make-coroutine-generator shares SRFI 121 binding"
  (eq? make-coroutine-generator (eval 'make-coroutine-generator (environment '(only (srfi 121) make-coroutine-generator)))))
(test-assert "list->generator shares SRFI 121 binding"
  (eq? list->generator (eval 'list->generator (environment '(only (srfi 121) list->generator)))))
(test-assert "vector->generator shares SRFI 121 binding"
  (eq? vector->generator (eval 'vector->generator (environment '(only (srfi 121) vector->generator)))))
(test-assert "reverse-vector->generator shares SRFI 121 binding"
  (eq? reverse-vector->generator (eval 'reverse-vector->generator (environment '(only (srfi 121) reverse-vector->generator)))))
(test-assert "string->generator shares SRFI 121 binding"
  (eq? string->generator (eval 'string->generator (environment '(only (srfi 121) string->generator)))))
(test-assert "bytevector->generator shares SRFI 121 binding"
  (eq? bytevector->generator (eval 'bytevector->generator (environment '(only (srfi 121) bytevector->generator)))))
(test-assert "make-for-each-generator shares SRFI 121 binding"
  (eq? make-for-each-generator (eval 'make-for-each-generator (environment '(only (srfi 121) make-for-each-generator)))))
(test-assert "make-unfold-generator shares SRFI 121 binding"
  (eq? make-unfold-generator (eval 'make-unfold-generator (environment '(only (srfi 121) make-unfold-generator)))))
(test-assert "gcons* shares SRFI 121 binding"
  (eq? gcons* (eval 'gcons* (environment '(only (srfi 121) gcons*)))))
(test-assert "gappend shares SRFI 121 binding"
  (eq? gappend (eval 'gappend (environment '(only (srfi 121) gappend)))))
(test-assert "gcombine shares SRFI 121 binding"
  (eq? gcombine (eval 'gcombine (environment '(only (srfi 121) gcombine)))))
(test-assert "gfilter shares SRFI 121 binding"
  (eq? gfilter (eval 'gfilter (environment '(only (srfi 121) gfilter)))))
(test-assert "gremove shares SRFI 121 binding"
  (eq? gremove (eval 'gremove (environment '(only (srfi 121) gremove)))))
(test-assert "gtake shares SRFI 121 binding"
  (eq? gtake (eval 'gtake (environment '(only (srfi 121) gtake)))))
(test-assert "gdrop shares SRFI 121 binding"
  (eq? gdrop (eval 'gdrop (environment '(only (srfi 121) gdrop)))))
(test-assert "gtake-while shares SRFI 121 binding"
  (eq? gtake-while (eval 'gtake-while (environment '(only (srfi 121) gtake-while)))))
(test-assert "gdrop-while shares SRFI 121 binding"
  (eq? gdrop-while (eval 'gdrop-while (environment '(only (srfi 121) gdrop-while)))))
(test-assert "gdelete shares SRFI 121 binding"
  (eq? gdelete (eval 'gdelete (environment '(only (srfi 121) gdelete)))))
(test-assert "gdelete-neighbor-dups shares SRFI 121 binding"
  (eq? gdelete-neighbor-dups (eval 'gdelete-neighbor-dups (environment '(only (srfi 121) gdelete-neighbor-dups)))))
(test-assert "gindex shares SRFI 121 binding"
  (eq? gindex (eval 'gindex (environment '(only (srfi 121) gindex)))))
(test-assert "gselect shares SRFI 121 binding"
  (eq? gselect (eval 'gselect (environment '(only (srfi 121) gselect)))))
(test-assert "generator->list shares SRFI 121 binding"
  (eq? generator->list (eval 'generator->list (environment '(only (srfi 121) generator->list)))))
(test-assert "generator->reverse-list shares SRFI 121 binding"
  (eq? generator->reverse-list (eval 'generator->reverse-list (environment '(only (srfi 121) generator->reverse-list)))))
(test-assert "generator->vector shares SRFI 121 binding"
  (eq? generator->vector (eval 'generator->vector (environment '(only (srfi 121) generator->vector)))))
(test-assert "generator->vector! shares SRFI 121 binding"
  (eq? generator->vector! (eval 'generator->vector! (environment '(only (srfi 121) generator->vector!)))))
(test-assert "generator->string shares SRFI 121 binding"
  (eq? generator->string (eval 'generator->string (environment '(only (srfi 121) generator->string)))))
(test-assert "generator-fold shares SRFI 121 binding"
  (eq? generator-fold (eval 'generator-fold (environment '(only (srfi 121) generator-fold)))))
(test-assert "generator-for-each shares SRFI 121 binding"
  (eq? generator-for-each (eval 'generator-for-each (environment '(only (srfi 121) generator-for-each)))))
(test-assert "generator-find shares SRFI 121 binding"
  (eq? generator-find (eval 'generator-find (environment '(only (srfi 121) generator-find)))))
(test-assert "generator-count shares SRFI 121 binding"
  (eq? generator-count (eval 'generator-count (environment '(only (srfi 121) generator-count)))))
(test-assert "generator-any shares SRFI 121 binding"
  (eq? generator-any (eval 'generator-any (environment '(only (srfi 121) generator-any)))))
(test-assert "generator-every shares SRFI 121 binding"
  (eq? generator-every (eval 'generator-every (environment '(only (srfi 121) generator-every)))))
(test-assert "generator-unfold shares SRFI 121 binding"
  (eq? generator-unfold (eval 'generator-unfold (environment '(only (srfi 121) generator-unfold)))))
(test-error "SRFI 121 excludes accumulators" #t
  (eval 'make-accumulator (environment '(srfi 121))))
(test-error "SRFI 121 excludes later generator additions" #t
  (eval 'circular-generator (environment '(srfi 121))))
(test-equal '(1 2 3) (generator->list ((eval 'generator (environment '(srfi 121))) 1 2 3)))
(test-end "canonical queue and historical generator bindings")
