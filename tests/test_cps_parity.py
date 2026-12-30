"""Run identical Scheme programs against explicit R7RS expectations on both targets."""

import shutil
import subprocess
import unittest

from ocotillo.lang.javascript import compile_expression
from ocotillo.lang.module import Compiler
from ocotillo.lang.read import SourceReader
from ocotillo.lang.python_cps import compile_module, evaluate_program


# The expression cases can also run inside a selected Python procedure.
EXPRESSIONS = {
    "rationalize report examples": (42, """
        (if (and (eqv? (rationalize (exact .3) 1/10) 1/3)
                 (eqv? (rationalize .3 1/10) (/ 1.0 3))
                 (eqv? (rationalize 3/10 .1) (/ 1.0 3))
                 (eqv? (rationalize -3/10 1/10) -1/3)) 42 0)"""),
    "rationalize closed endpoints": (42, """
        (if (and (eqv? (rationalize 5/12 1/12) 1/2)
                 (eqv? (rationalize 7/12 1/12) 1/2)
                 (eqv? (rationalize -5/4 1/4) -1)
                 (eqv? (rationalize 8/5 3/5) 1)
                 (eqv? (rationalize -3 3) 0)
                 (eqv? (rationalize 15/7 0) 15/7)
                 (eqv? (rationalize 15/7 -1/7) 2)
                 (eqv? (rationalize -0.0 0) 0.0)) 42 0)"""),
    "rationalize first class and wide arithmetic": (42, """
        (let ((f rationalize))
          (if (and (eqv? (+ 1 (apply f '(3/10 1/10))) 4/3)
                   (eqv? (f 90071992547409931/10 1/20) 63050394783186952/7)
                   (eqv? (f 90071992547409931/10 0) 90071992547409931/10)) 42 0))"""),
    "rationalize long continued fraction": (42, """
        (let loop ((i 1500) (a 0) (b 1))
          (if (= i 0)
              (let ((x (/ a b))) (if (eqv? (rationalize x (/ 1 (* 4 b b))) x) 42 0))
              (loop (- i 1) b (+ a b))))"""),
    "rationalize special values": (42, """
        (let ((both (rationalize +inf.0 -inf.0)) (huge (expt 10 400))
              (nan (rationalize +nan.0 0)))
          (if (and (not (= both both)) (not (= nan nan))
                   (eqv? (rationalize -inf.0 2) -inf.0)
                   (eqv? (rationalize huge +inf.0) 0.0)
                   (eqv? (rationalize 1.0 huge) 0.0)
                   (eqv? (rationalize huge 0.0) +inf.0)) 42 0))"""),
    "IO predicates reject generic errors and lookalikes": (42, """
        (let ((e (guard (obj (else obj)) (error "read-error" 'file-error))))
          (if (and (error-object? e) (not (read-error? e)) (not (file-error? e))
                   (not (file-error? 'file-error)) (not (read-error? '(read-error)))
                   (not (read-error? (eof-object))) (not (file-error? #f))) 42 0))"""),
    "IO predicates reject closed port errors": (42, """
        (let ((p (open-input-string "x")))
          (close-port p)
          (guard (e ((read-error? e) 0) ((file-error? e) 0) (else 42)) (read-char p) 0))"""),
    **{f"reject {expr}": (42, f"(guard (e (else 42)) {expr} 0)")
       for expr in ("(rationalize #t 1)", "(rationalize 1 2+3i)", "(rationalize 1)",
                    "(read-error?)", "(file-error? 1 2)")},
    "text port lookahead and line boundaries": (42, r"""
        (let ((p (open-input-string "🌵a\r\nb\rc\n\nlast")))
          (if (and (port? p) (textual-port? p) (input-port-open? p)
                   (not (output-port? p)) (not (binary-port? p))
                   (eqv? (peek-char p) (peek-char p))
                   (string=? (read-string 0 p) "")
                   (string=? (read-string 1 p) "🌵")
                   (eqv? (peek-char p) #\a) (string=? (read-line p) "a")
                   (string=? (read-line p) "b") (string=? (read-line p) "c")
                   (string=? (read-line p) "") (string=? (read-line p) "last")
                   (char-ready? p) (eq? (eof-object) (peek-char p))
                   (eof-object? (read-line p)) (eof-object? (read-char p))
                   (eof-object? (read-string 1 p))) 42 0))"""),
    "text output slices and snapshots": (42, r"""
        (let ((p (open-output-string)))
          (write-string "!🌵az" p 1 3)
          (string-set! (get-output-string p) 0 #\X)
          (write-char #\! p) (newline p) (flush-output-port p)
          (close-output-port p) (close-port p)
          (if (and (output-port? p) (not (output-port-open? p))
                   (string=? (get-output-string p) "🌵a!\n")) 42 0))"""),
    "bytevector input partial reads": (42, """
        (let* ((src (bytevector 0 255 2 3)) (p (open-input-bytevector src))
               (out (make-bytevector 6 42)))
          (bytevector-u8-set! src 0 1)
          (if (and (binary-port? p) (not (textual-port? p)) (u8-ready? p)
                   (= 0 (peek-u8 p)) (= 0 (read-u8 p))
                   (equal? #u8() (read-bytevector 0 p))
                   (= 255 (peek-u8 p)) (equal? #u8(255) (read-bytevector 1 p))
                   (= 0 (read-bytevector! out p 1 1))
                   (= 2 (read-bytevector! out p 2 5))
                   (equal? out #u8(42 42 2 3 42 42))
                   (u8-ready? p) (eof-object? (read-bytevector! out p))
                   (eof-object? (peek-u8 p)) (eof-object? (read-u8 p))
                   (eof-object? (read-bytevector 3 p))
                   (begin (close-input-port p) (close-input-port p)
                          (and (input-port? p) (not (input-port-open? p))))) 42 0))"""),
    "bytevector output snapshots and dynamic input": (42, """
        (let ((p (open-output-bytevector)))
          (parameterize ((current-output-port p))
            (write-bytevector #u8(0 1 2 3) p 1 3)
            (bytevector-u8-set! (get-output-bytevector p) 0 0)
            (write-u8 255) (flush-output-port))
          (close-output-port p)
          (parameterize ((current-input-port (open-input-bytevector (get-output-bytevector p))))
            (if (and (= 1 (peek-u8)) (= 1 (read-u8))
                     (equal? #u8(2 255) (read-bytevector 10))) 42 0)))"""),
    "bad read range leaves cursor and target intact": (42, """
        (let ((v (bytevector 1 2)) (p (open-input-bytevector #u8(42))))
          (guard (e (else (if (equal? v #u8(1 2)) (read-u8 p) 0)))
            (read-bytevector! v p 1 3) 0))"""),
    "direct port callback": (42, """
        (let* ((p (open-input-bytevector #u8(42))) (v (call-with-port p read-u8)))
          (if (input-port-open? p) 0 v))"""),
    "port callback multiple values": (42, """
        (let ((p (open-output-string)))
          (call-with-values
            (lambda () (call-with-port p (lambda (out) (values 2 40))))
            (lambda (x y) (if (output-port-open? p) 0 (+ x y)))))"""),
    "escape and reenter port callback and parameter": (42, """
        (let ((p (open-output-string)) (saved #f) (original (current-output-port)))
          (let ((result
                 (call/cc (lambda (leave)
                   (call-with-port p (lambda (out)
                     (parameterize ((current-output-port out))
                       (write-string "a")
                       (call/cc (lambda (k) (set! saved k) (leave #f)))
                       (write-string "b") #t)))))))
            (if (not (eq? original (current-output-port))) 0
                (if result
                    (if (and (not (output-port-open? p))
                             (string=? (get-output-string p) "ab")) 42 0)
                    (if (output-port-open? p) (saved #t) 0)))))"""),
    "error port is independent and exception bypasses close": (42, """
        (let ((p (open-output-string)) (old (current-error-port)))
          (guard (e (else (if (and (eq? old (current-error-port))
                                   (string=? (get-output-string p) "error")
                                   (output-port-open? p)) 42 0)))
            (parameterize ((current-error-port p))
              (call-with-port p (lambda (out)
                (write-string "error" (current-error-port)) (raise 1))))))"""),
    **{f"port rejects {name}": (42, f"(guard (e (else 42)) {expression} 0)")
       for name, expression in (
           ("invalid slice", '(write-string "hi" (open-output-string) 1 3)'),
           ("invalid byte", '(write-u8 256 (open-output-bytevector))'),
           ("negative count", '(read-string -1 (open-input-string ""))'),
           ("closed input", '(let ((p (open-input-string "x"))) (close-port p) (read-char p))'),
           ("closed output", '(let ((p (open-output-bytevector))) (close-port p) (write-u8 1 p))'),
           ("bad snapshot", '(get-output-string (open-output-bytevector))'),
           ("wrong direction", '(read-char (open-output-string))'),
           ("wrong mode", '(read-u8 (open-input-string "hi"))'),
           ("bad parameter", '(parameterize ((current-input-port (open-output-string))) 1)'),
           ("wrong arity", '(read-char (open-input-string "hi") 0)'),
       )},
    "shortest list with circular input": (42, """
        (let ((xs (list 20)))
          (set-cdr! xs xs)
          (if (equal? (map + xs '(1 2 3)) '(21 22 23)) 42 0))"""),
    "reenter middle of list map": (42, """
        (let ((saved #f) (first #f))
          (let ((xs (map (lambda (x)
                           (if (= x 2) (call/cc (lambda (k) (set! saved k) 20)) x))
                         '(1 2 3))))
            (if first
                (if (and (equal? first '(1 20 3)) (equal? xs '(1 22 3))) 42 0)
                (begin (set! first xs) (saved 22)))))"""),
    "return multiple values from handler": (42, """
        (call-with-values
          (lambda ()
            (with-exception-handler (lambda (x) (values 2 40))
              (lambda () (raise-continuable 0))))
          +)"""),
    "vector escape": (42, """
        (call/cc (lambda (exit) (vector-map (lambda (x) (exit x)) #(42))))"""),
    "map preserves earlier result": (42, """
        (let ((saved #f) (old #f))
          (let ((v (vector-map (lambda (x) (call/cc (lambda (k) (set! saved k) x))) #(2))))
            (if old (+ (vector-ref old 0) (vector-ref v 0))
                (begin (set! old v) (saved 40)))))"""),
    "string result snapshots": (42, """
        (let ((saved #f) (old #f))
          (let ((s (string-map (lambda (x) (call/cc (lambda (k) (set! saved k) x))) "a")))
            (if old (if (and (string=? old "a") (string=? s "b")) 42 0)
                (begin (set! old s) (saved #\\b)))))"""),
    "unequal iteration lengths": (42, """
        (if (and (equal? (vector-map + #(1 2) #(3)) #(4))
                 (string=? (string-map (lambda (x y) y) "ab" "c") "c")
                 (equal? (member 2 '(1 2)) '(2))
                 (equal? (assoc 1 '((1 . a))) '(1 . a))) 42 0)"""),
    **{f"resume {name} twice": (42, f"""
        (let ((saved #f) (visits 0))
          ({name} {args})
          (set! visits (+ visits 1))
          (if (< visits 3) (saved #t) (+ visits 39)))""")
       for name, args in (
           ("vector-for-each", "(lambda (x) (call/cc (lambda (k) (set! saved k)))) #(1)"),
           ("string-for-each", '(lambda (x) (call/cc (lambda (k) (set! saved k)))) "a"'),
           ("member", "1 '(1) (lambda (x y) (call/cc (lambda (k) (set! saved k) #t)))"),
           ("assoc", "1 '((1 . 2)) (lambda (x y) (call/cc (lambda (k) (set! saved k) #t)))"),
       )},

    "bytevector contents": (42, """
        (let ((x (bytevector 1 2)) (y (make-bytevector 2 1)))
          (bytevector-u8-set! y 1 2)
          (if (and (equal? x y) (not (eqv? x y))
                   (not (equal? x #u8(1))) (not (equal? x #u8(1 3)))
                   (not (equal? x #(1 2)))
                   (equal? (vector x) (vector #u8(1 2)))) 42 0))"""),
    "counter": (42, """
        (if (string=? "Count: 42" (string-append "Count: " (number->string (+ 41 1)))) 42 0)"""),
    "fresh number strings": (42, """
        (let ((s (number->string 12)))
          (string-set! s 0 #\\4)
          (if (string=? "12" (number->string 12)) (string->number s) 0))"""),
    "read exact numbers": (42, """
        (if (and (eqv? (string->number "#e0.1") 1/10)
                 (eqv? (string->number "#e-.12S+2") -12)
                 (eqv? (string->number "#i#X2A") 42.0)
                 (eqv? (string->number "#D#e4.2e1" 16) 42)
                 (eqv? (string->number "3@0") 3)
                 (eqv? (string->number "1/2-i") 1/2-1i)
                 (eqv? (string->number "1e-2+2e+1i") 0.01+20.0i)) 42 0)"""),
    "exact radix round trips": (42, """
        (let ((x -123456789012345678900000000001/7+11/23i))
          (if (and (eqv? (string->number (number->string x 16) 16) x)
                   (string=? (number->string 10-15i 16) "a-fi")
                   (eqv? (string->number "#xA-Fi") 10-15i)
                   (string=? (number->string 18 36) "i")
                   (= (string->number "i" 36) 18)
                   (= (apply string->number '("101010" 2)) 42)
                   (equal? (map number->string '(1 2 3)) '("1" "2" "3"))) 42 0))"""),
    "inexact spelling": (42, """
        (if (and (string=? (number->string -0.0) "-0.0")
                 (string=? (number->string +inf.0) "+inf.0")
                 (string=? (number->string (string->number "-nan.0")) "+nan.0")
                 (string=? (number->string 1e-7) "1.0e-07")
                 (string=? (number->string 1e17) "1.0e+17")
                 (eqv? (string->number "-0.0") -0.0)
                 (eqv? (string->number "42.") 42.0)) 42 0)"""),
    "reject partial numeric reads": (42, """
        (if (or (string->number "") (string->number " 1") (string->number "1 ")
                (string->number "1/0") (string->number "1/+2") (string->number "3i")
                (string->number "#x#b10") (string->number "#e+inf.0")
                (string->number "#i#e10")
                (string->number "1e+")
                (string->number "0x10") (string->number "123junk")
                (string->number "2" 2) (string->number "1..0")) 0 42)"""),
    "symbols and booleans": (42, """
        (let ((s (string->symbol "two-words")))
          (if (and (boolean? #f) (not (boolean? 0)) (boolean=? #t #t #t)
                   (symbol? s) (not (symbol? "two-words")) (symbol=? s 'two-words s)
                   (string=? "two-words" (symbol->string s))) 42 0))"""),
    "character and string scalar order": (42, """
        (if (and (char=? #\\a #\\a) (char<=? #\\a #\\a #\\z)
                 (char<? #\\xE000 #\\x10000) (char>? #\\b #\\a) (char>=? #\\b #\\b)
                 (string<? "a" "aa" "b") (string>? "𐀀" "\\xe000;")
                 (string>=? "b" "b" "a") (not (string<=? "a" "c" "b"))) 42 0)"""),
    "association and pair operations": (42, """
        (let* ((xs '((a . 42) (b . 2) (c . 3))) (copy (list-copy xs)))
          (if (and (not (eq? xs copy)) (eq? (car xs) (car copy))
                   (eq? (assq 'a xs) (car xs)) (eq? (assv 'b xs) (cadr xs))
                   (eq? (caar (cddr xs)) 'c) (not (assq 'x xs))
                   (equal? (memq 'b '(a b c)) '(b c))
                   (equal? (memv 2/3 '(1 2/3 3)) '(2/3 3))
                   (not (memv 1.0 '(1))) (equal? (list-copy '(1 . 2)) '(1 . 2)))
              (cdar xs) 0))"""),
    "utf8 slices include BOM": (42, """
        (let ((bytes (bytevector-append #u8(0 239 187 191)
                       (string->utf8 "x🌵y" 1 2) (bytevector))))
          (if (and (equal? bytes #u8(0 239 187 191 240 159 140 181))
                   (string=? (utf8->string bytes 1 8) "\\xfeff;🌵")
                   (equal? (bytevector-append) #u8())) 42 0))"""),
    "overlap and fill": (42, """
        (let ((v (vector 1 2 3 4)) (s (string-copy "abcd")) (b (bytevector 1 2 3)))
          (vector-copy! v 1 v 0 3) (vector-fill! v 42 0 1)
          (string-copy! s 0 s 1) (string-fill! s #\\x 2)
          (bytevector-copy! b 1 b 0 2)
          (if (and (equal? v #(42 1 2 3)) (string=? s "bcxx")
                   (equal? b #u8(1 1 2))) 42 0))"""),
    "circular list indexing": (42, """
        (let ((xs (list 1 2)))
          (set-cdr! (cdr xs) xs)
          (list-set! xs 5 42)
          (if (and (eq? xs (list-tail xs 4)) (null? (list-tail '(1 2) 2))
                   (= (list-ref xs 1) 42))
              (apply list-ref (list xs 7)) 0))"""),
    "invalid list mutation": (42, """
        (let ((xs (list 42)))
          (guard (e ((error-object? e) (car xs)))
            (list-set! xs -1 0) 0))"""),
    "large mixed comparison": (42, """
        (let ((big (expt 2 1000)))
          (if (and (= big (inexact big)) (< (- big 1) (inexact big))
                   (> (+ big 1) (inexact big)) (= (expt 2 -3) 1/8)) 42 0))"""),
    "exact root": (42, """
        (call-with-values (lambda () (exact-integer-sqrt 1765))
          (lambda (s r) (if (= r 1) s 0)))"""),
    "subnormal round trip": (42, """
        (if (and (= (inexact (exact 5e-324)) 5e-324)
                 (< (/ (expt 10 400) 3) +inf.0)) 42 0)"""),
    "mixed in narrow program": (42, "(if (and (= 1 1.0) (= (+ 1 1.0) 2)) 42 0)"),
    "mixed in wide program": (42, "(begin 1/2 (if (and (= 1 1.0) (= (+ 1 1.0) 2)) 42 0))"),
    "first class arithmetic": (42, """
        (if (and (apply = '(1 1.0 1)) (apply < '(1 1.5 2))
                 (eqv? (apply + '(1 0.5 1/2)) 2.0) (= (*) 1) (= (+) 0)) 42 0)"""),
    "eager chain": (42, """
        (let ((n 0)) (< 2 1 (begin (set! n (+ n 42)) 3)) n)"""),
    "numeric precision": (42, """
        (if (and (not (= 1/10 0.1)) (= (exact 0.5) 1/2)
                 (> 9007199254740993 9007199254740992.0)
                 (not (= 9007199254740993 9007199254740992.0))) 42 0)"""),
    "equality domains": (42, """
        (if (and (not (eq? #t 1)) (not (eqv? #f 0)) (not (equal? #t 1))
                 (= 1 1.0) (not (eqv? 1 1.0)) (not (equal? '(1) '(1.0)))
                 (eqv? (/ 3 6) 1/2) (not (eqv? 1/2 0.5))) 42 0)"""),
    "signed zeros": (42, """
        (if (and (= 0.0 -0.0) (not (eqv? 0.0 -0.0)) (not (equal? 0.0 -0.0))
                 (eqv? (- 0.0) -0.0) (eqv? (+ -0.0) -0.0) (= (/ 1 -0.0) -inf.0)) 42 0)"""),
    "complex equivalence": (42, """
        (if (and (= 1+2i 1.0+2.0i) (not (eqv? 1+2i 1.0+2.0i))
                 (eqv? (* 1+2i 3+4i) -5+10i)
                 (= 1.0+0.0i 1.0) (not (real? 1.0+0.0i))
                 (not (eqv? 1.0+0.0i 1.0))) 42 0)"""),
    "NaN and infinity": (42, """
        (if (and (not (= +nan.0 +nan.0)) (not (<= +nan.0 2))
                 (not (= (max 2 +nan.0) 2)) (not (= (min 2 +nan.0) 2))
                 (not (integer? +inf.0)) (not (rational? +nan.0))
                 (eqv? (max 2 1.0) 2.0) (= +inf.0 +inf.0)) 42 0)"""),
    "cyclic equal": (42, """
        (let ((a (list 1)) (b (list 1 1)) (x (vector 0)) (y (vector 0)))
          (set-cdr! a a) (set-cdr! (cdr b) b)
          (vector-set! x 0 x) (vector-set! y 0 y)
          (if (and (equal? a b) (equal? x y)
                   (equal? (vector (string-copy "hi") 1/2) (vector "hi" 1/2)))
              (begin (set-car! b 1.0) (if (equal? a b) 0 42)) 0))"""),
    "integer operations": (42, """
        (if (and (eqv? (quotient 7.0 2) 3.0) (= (floor-remainder -5 2) 1)
                 (= (remainder -5 2) -1) (= (modulo 5 -2) -1)
                 (= (round 5/2) 2) (= (round -3.5) -4) (= (truncate -5/2) -2)
                 (= (gcd -12 18) 6) (eqv? (lcm 4 6.0) 12.0)) 42 0)"""),
    "integer division results": (42, """
        (call-with-values (lambda () (floor/ -5.0 2))
          (lambda (q r) (if (and (eqv? q -3.0) (eqv? r 1.0)) 42 0)))"""),
    "resumption validates pending addition": (42, """
        (let ((saved #f))
          (guard (e ((error-object? e) 42))
            (let ((x (+ 1 (call/cc (lambda (k) (set! saved k) 0)))))
              (if (= x 1) (saved #t) 0))))"""),
    **{f"reject {i}": (42, f"(guard (e ((error-object? e) 42)) {expr} 0)")
       for i, expr in enumerate((
           '(utf8->string #u8(255))', '(string->utf8 "x" -1)', '(bytevector-append #(1))',
           '(vector-copy! (vector 1) 1 #(2))', '(symbol->string "x")',
           '(number->string #t)', '(number->string 1.0 2)', '(number->string 3 37)',
           '(string->number #f)', '(string->number "42" 1)', '(string->number "42" 10.0)',
           '(number->string)', '(string->number "1" 2 3)',
           '(= #t 1)', '(= "abc" "abc")', '(+ "a" "b")', '(* "a" 3)', '(+ #t 1)',
           '(< "a" "b")', '(apply + (list #t 1))', '(apply = (list #f 0))',
           '(< 3 2 #t)', '(= 1 2 "x")', '(> 1+2i 2)', '(odd? #t)', '(abs #t)',
           '(exact #t)', '(inexact #f)', '(exact? #t)', '(zero? #f)', '(floor #t)',
           '(truncate-remainder 3/2 2)', '(floor-quotient 3.0+0.0i 2)',
           '(floor-quotient +inf.0 1)', '(remainder 1 #t)', '(/ 1.0 0)', '(/ #t 1)',
           '(list-ref (list 1 2) #t)', '(list-tail (list 1) 0.0)',
           '(list-ref (list 1) 1)', '(list-set! (list 1) 1 0)',
       ))},
    "case key and recipient evaluated once": (42, """
        (let ((count 0))
          (case (begin (set! count (+ count 1)) 1)
            ((#t 1.0) 0)
            ((1) => (begin (set! count (+ 1 count))
                           (lambda (v) (+ (* count 20) (+ 1 v)))))
            (else 0)))"""),
    "case tail recipient": (42, """
        (let loop ((i 4096))
          (case i ((0) 42) (else => (lambda (key) (loop (- key 1))))))"""),
    "case rationals": (42, "(case 3/4 ((0.75) 0) ((1/2 3/4) 42) (else 1))"),
    "case complex": (42, "(case 1+2i ((1.0+2.0i) 0) ((1+2i) 42) (else 1))"),
    "case signed zero": (42, "(case -0.0 ((0.0) 0) (else 42))"),
    "case symbols": (42, "(case 'ok ((oops) 0) ((ok) 42))"),
    "resume in case key": (42, """
        (let ((saved #f))
          (case (call/cc (lambda (k) (set! saved k) 1))
            ((1) (saved 2))
            ((2) 42)
            (else 0)))"""),
    "nested winds reenter a handler with two values": (12341234, """
        (let ((saved #f) (trace 0) (p (make-parameter 9)))
          (define (mark n) (set! trace (+ (* 10 trace) n)))
          (let ((result
                 (dynamic-wind (lambda () (mark 1))
                   (lambda ()
                     (parameterize ((p 2))
                       (with-exception-handler
                         (lambda (n) (values (p) n))
                         (lambda ()
                           (dynamic-wind (lambda () (mark (p)))
                             (lambda ()
                               (call-with-values
                                 (lambda ()
                                   (raise-continuable
                                     (call/cc (lambda (k) (set! saved k) 0))))
                                 (lambda (a b) (+ a b))))
                             (lambda () (mark 3)))))))
                   (lambda () (mark 4)))))
            (if (= result 2) (saved 40)
                (if (and (= result 42) (= (p) 9)) trace 0))))"""),
    "resumed producer supplies zero values": (42, """
        (let ((saved #f))
          (call-with-values
            (lambda () (call/cc (lambda (k) (set! saved k) 1)))
            (lambda results (if (null? results) 42 (saved)))))"""),
    "resumed producer supplies multiple values twice": (42, """
        (let ((saved #f) (n 0))
          (call-with-values
            (lambda () (call/cc (lambda (k) (set! saved k) (values 0 1))))
            (lambda (a b)
              (set! n (+ n 1))
              (if (< n 3) (saved (+ a 20) b) (+ a b 1)))))"""),
    "mutual letrec retains caller": (42, """
        (let ((saved #f))
          (letrec ((even (lambda (n) (if (= n 0)
                        (call/cc (lambda (k) (set! saved k) 0)) (odd (- n 1)))))
                   (odd (lambda (n) (even (- n 1)))))
            (let ((x (+ 2 (even 20000)))) (if (= x 2) (saved 40) x))))"""),
    "internal definitions share locations": (42, """
        (let ()
          (define saved #f)
          (define (take) (call/cc (lambda (k) (set! saved k) 0)))
          (define n (take))
          (define (again) (if (< n 2) (saved (+ n 1)) (+ 40 n)))
          (again))"""),
    "internal record survives reentry": (42, """
        (let ()
          (define-record-type box (make-box x) box? (x unbox put!))
          (define b (make-box 40))
          (define saved #f)
          (define x (call/cc (lambda (k) (set! saved k) 0)))
          (put! b (+ (unbox b) 1))
          (if (= x 0) (saved 1) (if (box? b) (unbox b) 0)))"""),
    "multi-shot lexical locations": (42, """
        (let ((saved #f) (count 0))
          (let ((n (call/cc (lambda (k) (set! saved k) 0))))
            (set! count (+ count 1))
            (if (< n 2) (saved (+ n 1)) (+ (* 10 count) 12))))"""),
    "abandon pending computation": (42, """
        (+ 2 (call/cc (lambda (exit) (+ 100 (apply exit '(40))))))"""),
    "apply splices final proper list": (42, """
        (call-with-values
          (lambda () (call/cc (lambda (k) (apply k 20 '(12 10)))))
          (lambda (a b c) (+ a (+ b c))))"""),
    "missing argument": (42, """
        (guard (e ((error-object? e) 42)) ((lambda (x y) x) 1))"""),
    "extra argument": (42, """
        (guard (e ((error-object? e) 42)) ((lambda (x) x) 1 2))"""),
    "missing rest prefix": (42, """
        (guard (e ((error-object? e) 42)) ((lambda (x . rest) x)))"""),
    "wrong number of results": (42, """
        (guard (e ((error-object? e) 42))
          (call-with-values (lambda () (values 1 2)) (lambda (x) x)))"""),
    "bad arity through apply": (42, """
        (guard (e ((error-object? e) 42)) (apply car '((1) (2))))"""),
    "bad arity on control operation": (42, """
        (guard (e ((error-object? e) 42)) (call/cc (lambda (k) 0) 1))"""),
    "bad pair operand": (42, """
        (guard (e ((error-object? e) 42)) (car 42))"""),
    "invalid string operand": (42, """
        (guard (e ((error-object? e) 42)) (string-append "abc" 4))"""),
    "invalid vector operand": (42, """
        (guard (e ((error-object? e) 42)) (vector-append 4))"""),
    "index outside vector": (42, """
        (guard (e ((error-object? e) 42)) (vector-ref #(2) 2))"""),
    "index outside string": (42, """
        (guard (e ((error-object? e) 42)) (string-ref "x" 2))"""),
    "unwind on empty pair": (42, """
        (let ((n 1))
          (guard (e ((error-object? e) n))
            (dynamic-wind (lambda () 0)
              (lambda () (car '()))
              (lambda () (set! n 42)))))"""),
    "arity failure on reentry": (42, """
        (let ((saved #f))
          (guard (e ((error-object? e) 42))
            (let-values (((x y) (call/cc (lambda (k) (set! saved k) (values 1 2)))))
              (saved x))))"""),
    "zero values on reentry": (42, """
        (let ((saved #f))
          (call-with-values
            (lambda () (call/cc (lambda (k) (set! saved k) 1)))
            (lambda xs (if (pair? xs) (saved) 42))))"""),
    "receive through a first-class operation": (42, """
        (let ((cc call-with-current-continuation) (receive call-with-values))
          (receive (lambda () (cc (lambda (k) (k 20 22)))) +))"""),
    "reuse a multi-value return": (42, """
        (let ((saved #f))
          (let-values (((a b) (call/cc (lambda (k) (set! saved k) (values 0 40)))))
            (if (< a 2) (saved (+ a 1) b) (+ a b))))"""),
    "wind forwards results": (42, """
        (let-values (((a b) (dynamic-wind (lambda () (values))
                              (lambda () (values 40 2)) (lambda () (values 6 7)))))
          (+ a b))"""),
    "sibling winds retain common ancestor": (1234235, """
        (let ((saved #f) (once #t) (trace 0))
          (let ((mark (lambda (n) (set! trace (+ (* trace 10) n)))))
            (dynamic-wind
              (lambda () (mark 1))
              (lambda ()
                (dynamic-wind (lambda () (mark 2))
                  (lambda () (call/cc (lambda (k) (set! saved k) 0)))
                  (lambda () (mark 3)))
                (if once
                    (begin (set! once #f)
                      (dynamic-wind (lambda () 0) (lambda () (saved 0))
                        (lambda () (mark 4))))
                    0))
              (lambda () (mark 5)))
            trace))"""),
    "return repeatedly into before hook": (3, """
        (let ((saved #f) (n 0))
          (dynamic-wind
            (lambda () (call/cc (lambda (k) (set! saved k) 0)))
            (lambda () (set! n (+ n 1))) (lambda () 0))
          (if (< n 3) (saved 0) n))"""),
    "return repeatedly into after hook": (13, """
        (let ((saved #f) (n 0) (visits 0))
          (dynamic-wind (lambda () 0)
            (lambda () (set! visits (+ visits 10)))
            (lambda () (call/cc (lambda (k) (set! saved k) 0))
                       (set! n (+ n 1))))
          (if (< n 3) (saved 0) (+ visits n)))"""),
    "parameter and wind reentry order": (1222, """
        (let ((trace 0) (saved #f) (p (make-parameter 9)))
          (let ((mark (lambda () (set! trace (+ (* trace 10) (p))))))
            (parameterize ((p 1))
              (dynamic-wind mark
                (lambda ()
                  (call/cc (lambda (k) (set! saved k) 0))
                  (p 2))
                mark))
            (if (= trace 12) (begin (p 9) (saved 0)) trace)))"""),
    "converted parameter cells survive reentry": (243, """
        (let ((saved #f) (calls 0))
          (let ((p (make-parameter 0 (lambda (x) (set! calls (+ calls 1)) (+ x 1)))))
            (let ((v (parameterize ((p 41))
                       (call/cc (lambda (k) (set! saved k) 0))
                       (p))))
              (if (< calls 2) 0
                  (if saved (let ((k saved)) (set! saved #f) (k 0))
                      (+ (* 100 calls) (+ v (p))))))))"""),
    "capture during binding conversion": (42, """
        (let ((saved #f))
          (let ((p (make-parameter 1
                     (lambda (n) (if (= n 1) n
                       (call/cc (lambda (k) (set! saved k) n)))))))
            (let ((v (parameterize ((p 3)) (p))))
              (if (< v 41) (saved 41) (+ v (p))))))"""),
    "capture in make-parameter": (42, """
        (let ((saved #f))
          (let ((p (make-parameter 1
                     (lambda (n) (call/cc (lambda (k) (set! saved k) n))))))
            (if (= (p) 1) (saved 42) (p))))"""),
    "multiple values from continuable handler": (42, """
        (with-exception-handler (lambda (x) (values x 2))
          (lambda () (let-values (((a b) (raise-continuable 40))) (+ a b))))"""),
    "nested transfer restores handler after return": (42, """
        (with-exception-handler (lambda (x) (+ x 1))
          (lambda ()
            (let ((n (raise-continuable 40))) (raise-continuable n))))"""),
    "handler sees raising environment": (42, """
        (let ((p (make-parameter 0)))
          (with-exception-handler (lambda (x) (+ (p) x))
            (lambda () (parameterize ((p 40)) (raise-continuable 2)))))"""),
    "reenter a masked handler": (42, """
        (let ((saved #f))
          (let ((n (with-exception-handler (lambda (x) (+ 40 x))
                     (lambda ()
                       (with-exception-handler
                         (lambda (x)
                           (raise-continuable (call/cc (lambda (k) (set! saved k) x))))
                         (lambda () (raise-continuable 1)))))))
            (if (= n 41) (saved 2) n)))"""),
    "guard evaluates outside raise extent": (42, """
        (let ((p (make-parameter 40)))
          (guard (x (else (+ (p) x))) (parameterize ((p 0)) (raise 2))))"""),
    "unmatched guard restores raising environment": (42, """
        (let ((p (make-parameter 0)))
          (with-exception-handler (lambda (x) (+ (p) x))
            (lambda ()
              (guard (x ((= x 0) 7))
                (parameterize ((p 40)) (raise-continuable 2))))))"""),
    "unmatched noncontinuable guard reinstates outer handler": (42, """
        (call/cc (lambda (exit)
          (with-exception-handler (lambda (x) (if (error-object? x) (exit 42) 7))
            (lambda () (guard (x ((= x 0) 9)) (raise 1))))))"""),
    "returned noncontinuable handler signals secondary error": (42, """
        (guard (x ((error-object? x) 42))
          (with-exception-handler (lambda (x) x) (lambda () (raise 0))))"""),
    "exception exits run after hooks": (42, """
        (let ((n 0))
          (guard (x ((error-object? x) (+ n (car (error-object-irritants x)))))
            (dynamic-wind (lambda () 0) (lambda () (error "test" 2))
              (lambda () (set! n 40)))))"""),
    "deep dynamic exit and repeated entry": (6000, """
        (let ((saved #f) (n 0))
          (let ((mark (lambda () (set! n (+ n 1)))))
            (let nest ((i 1000))
              (if (= i 0)
                  (call/cc (lambda (k) (set! saved k) 0))
                  (dynamic-wind mark (lambda () (nest (- i 1))) mark)))
            (if (< n 6000) (saved 0) n)))"""),
    "tail recursion through capture": (42, """
        (call/cc (lambda (out)
          (let loop ((i 20000)) (if (= i 0) (out 42) (loop (- i 1))))))"""),
    "map callback retains prefix": (42, """
        (let ((saved #f))
          (let ((xs (map (lambda (x) (if (= x 2)
                           (call/cc (lambda (k) (set! saved k) x)) x)) '(40 2 1))))
            (if (= (car (cdr xs)) 2) (saved 1)
                (+ (car xs) (+ (car (cdr xs)) (car (cdr (cdr xs))))))))"""),
    "for-each callback resumes at next item": (42, """
        (let ((saved #f) (sum 0))
          (for-each (lambda (x)
                      (if (= x 1) (call/cc (lambda (k) (set! saved k) 0)) 0)
                      (set! sum (+ sum x))) '(36 1 2))
          (if (= sum 39) (saved 0) sum))"""),
}

PROGRAMS = {
    **EXPRESSIONS,
    "Unicode simple and full case": (42, r"""
        (import (scheme base) (scheme char))
        (if (and (eqv? (char-downcase #\x130) #\i)
                 (eqv? (char-upcase #\ß) #\ß)
                 (eqv? (char-upcase #\x1f80) #\x1f88)
                 (eqv? (char-foldcase #\x1e9e) #\ß)
                 (char-ci=? #\Σ #\ς #\σ)
                 (char-ci<? #\a #\B #\c)
                 (char-ci>=? #\Å #\å #\A)
                 (string-ci=? "Straße" "STRASSE")
                 (string-ci<? "a" "B" "c")
                 (string-ci>=? "😀" "\xe000;")
                 (string=? (string-foldcase "İΣﬃ") "i\x307;σffi")) 42 0)"""),
    "Unicode properties and decimal digit runs": (42, r"""
        (import (scheme base) (scheme char))
        (if (and (char-alphabetic? #\x345) (char-upper-case? #\x2160)
                 (char-lower-case? #\ς) (char-whitespace? #\x202f)
                 (not (char-whitespace? #\x1c))
                 (char-numeric? #\٣) (= (digit-value #\٣) 3)
                 (= (digit-value #\x1d7ff) 9) (not (digit-value #\²))) 42 0)"""),
    "complex exact roots and principal values": (42, """
        (import (scheme base) (scheme complex) (scheme inexact))
        (if (and (eqv? (sqrt 9/25) 3/5)
                 (eqv? (sqrt (expt 2 1200)) (expt 2 600))
                 (eqv? (magnitude 3/5+4/5i) 1)
                 (= (sqrt -4) 0+2i)
                 (= (sqrt 3+4i) 2+1i)
                 (= (log 8 2) 3)
                 (< (abs (- (angle (make-polar 5 1)) 1)) 1e-12)
                 (< (abs (- (real-part (acos 2.0-1e-8i)) 5.773502691896258e-9)) 1e-20)
                 (< (abs (- (imag-part (asin 1.0+1e-20i)) 1e-10)) 1e-21)
                 (negative? (imag-part (asin 2)))
                 (positive? (imag-part (acos 2)))
                 (positive? (imag-part (asin 2.0+0.0i)))
                 (negative? (imag-part (asin 2.0-0.0i)))
                 (negative? (imag-part (log -1.0-0.0i)))
                 (positive? (imag-part (log -0.0)))
                 (eqv? (atan -0.0 1.0) -0.0)
                 (nan? (sin +inf.0))
                 (guard (e (else #t)) (log 0) #f)) 42 0)"""),
    "analytic identities": (42, """
        (import (scheme base) (scheme complex) (scheme inexact))
        (let ((z 0.25+0.5i))
          (if (and (< (magnitude (- (sin (asin z)) z)) 1e-12)
                   (< (magnitude (- (cos (acos z)) z)) 1e-12)
                   (< (magnitude (- (tan (atan z)) z)) 1e-12)
                   (< (magnitude (- (exp (log z)) z)) 1e-12)) 42 0))"""),
    "cxr composition and first class imports": (42, """
        (import (scheme base) (prefix (scheme cxr) p:))
        (let ((f p:cadddr))
          (+ (p:caaar '(((40)))) (f '(0 0 0 2))))"""),
    "time units and monotonicity": (42, """
        (import (scheme base) (scheme time))
        (let ((first (current-jiffy)) (hz (jiffies-per-second)))
          (if (and (exact-integer? first) (exact-integer? hz) (positive? hz)
                   (inexact? (current-second)) (>= (current-jiffy) first)) 42 0))"""),
    "JSON shared character lookahead": (42, r"""
        (import (scheme base) (srfi 180))
        (let* ((p (open-input-string "40[2]")) (source (lambda () (read-char p)))
               (n (json-read source)))
          (+ n (vector-ref (json-read source) 0)))"""),
    "JSON duplicate keys and large integers": (42, r"""
        (import (scheme base) (srfi 180))
        (let ((s "{\"a\":9007199254740993,\"a\":[null,false]}") (p (open-output-string)))
          (json-write (json-read (open-input-string s)) p)
          (if (string=? s (get-output-string p)) 42 0))"""),
    "inexact predicates": (42, """
        (import (scheme base) (scheme inexact))
        (if (and (nan? (min 2 +nan.0)) (nan? (max +nan.0 2))
                 (infinite? -inf.0) (finite? (expt 10 400)) (finite? 1+2i)) 42 0)"""),
    "define-values with rest resumes consumers": (42, """
        (define saved #f)
        (define-values (x y . more)
          (call/cc (lambda (k) (set! saved k) (values 0 1 2))))
        (if (= x 0) (saved 39 1 2) (+ x y (car more)))"""),
    "case-lambda first matching clause and rest": (42, """
        (import (scheme base) (scheme case-lambda))
        (define saved #f)
        (define f (case-lambda
                    ((x) (call/cc (lambda (k) (set! saved k) x)))
                    ((x . rest) (+ x (car rest)))))
        (let ((x (+ 1 (f 0)))) (if (= x 1) (saved 39) (f x 2)))"""),
    "case-lambda arity error": (42, """
        (import (scheme base) (scheme case-lambda))
        (guard (e ((error-object? e) 42)) ((case-lambda ((x) x))))"""),
    "promise reentry keeps the first result and restores the parameter": (42, """
        (import (scheme base) (scheme lazy))
        (let ((saved #f) (count 0) (p (make-parameter 2)))
          (let ((promise (delay (+ (p) (call/cc (lambda (k) (set! saved k) 1))))))
            (let ((answer (parameterize ((p 19)) (force promise))))
              (set! count (+ count 1))
              (if (< count 3) (saved 100) (+ answer (force promise) (p))))))"""),
    "forcing twice retains memoized result": (42, """
        (import (scheme base) (scheme lazy))
        (define saved #f)
        (define n 0)
        (define p (delay (call/cc (lambda (k) (set! saved k) 20))))
        (let ((v (force p)))
          (set! n (+ n 1))
          (if (= n 1) (saved 100) (+ v (force p) n)))"""),
    "delay-force follows long chains": (42, """
        (import (scheme base) (scheme lazy))
        (define (down n)
          (delay-force (if (= n 0) (make-promise 42) (down (- n 1)))))
        (define p (down 20000))
        (if (promise? p) (force p) 0)"""),
    "initializer resumes remaining definitions": (42, """
        (define saved #f)
        (define x (call/cc (lambda (k) (set! saved k) 0)))
        (define y (+ x 2))
        (if (= y 2) (saved 40) y)"""),
    "renamed import": (42, """
        (import (rename (scheme base) (call/cc save) (values yield)))
        (let-values (((x y) (save (lambda (k) (yield 40 2))))) (+ x y))"""),
    "shadowed primitive": (42, """
        (let ((call/cc (lambda (n) (+ n 1))))
          (call-with-values (lambda () (values 41)) call/cc))"""),
}


class ParityTests(unittest.TestCase):
    def check_programs(self, target, run, programs):
        compiler = Compiler()
        compiler.bootstrap()
        checks = []
        for i, (name, (expected, source)) in enumerate(programs.items()):
            key = f"program{i}"
            compiler.env[key] = lambda source=source: run(source)
            checks.append(f'(test-equal "{name}" {expected} ({key}))')
        failures = compiler.evaluate_source(f"""
            (import (srfi 64))
            (test-begin "{target}")
            (define runner (test-runner-current))
            {' '.join(checks)}
            (test-end "{target}")
            (test-runner-fail-count runner)""", "<parity>")
        self.assertEqual(failures, 0, target)

    def test_direct_initializer_converter(self):
        env, _ = compile_module("""
            (define p (make-parameter 0 (lambda (n) (+ n 1))))
            (define saved #f)
            (define (run)
              (parameterize ((p 40))
                (call/cc (lambda (k) (set! saved k) 0))
                (p (p))
                (p)))""")
        self.assertEqual(env["run"](), 42)
        self.assertEqual(env["saved"](0), 43)
        self.assertEqual(env["p"](), 1)

    def test_python_programs(self):
        self.check_programs("Python CPS", evaluate_program, PROGRAMS)

    def test_generated_python_programs(self):
        def generated(source):
            # Leave declarations at top level and make the final value observable
            # after the generated Python executes in a fresh module.
            reader = SourceReader(source, "<parity>")
            forms = list(reader)
            start = reader.positions[id(forms[-1])]
            header = "" if source.lstrip().startswith("(import") else "(import (scheme base))"
            program = f"{header}{source[:start]}(define answer {source[start:]})"
            python = Compiler().run(program, "<parity>")
            env = {"__name__": "generated"}
            exec(python, env)
            return env["answer"]
        self.check_programs("generated Python", generated, PROGRAMS)

    def test_selected_procedures(self):
        def selected(source):
            env, chosen = compile_module(f"""
                (define (run)
                  (let ((start call/cc)) (start (lambda (unused) {source}))))""")
            self.assertIn("run", chosen)
            return env["run"]()
        self.check_programs("selected Python CPS", selected, EXPRESSIONS)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_javascript_programs(self):
        def javascript(source):
            js = compile_expression(source)
            return int(subprocess.check_output(
                ["node", "-e", f"console.log(String({js}))"], text=True, timeout=10
            ))
        self.check_programs("JavaScript CPS", javascript, PROGRAMS)
