(define-library (sxml private r7rs-compat)
  (export define define-syntax syntax-rules lambda quote quasiquote unquote
    unquote-splicing if cond case else => and or begin let let* letrec letrec*
    let-values let*-values define-values set! do
    guard raise raise-continuable with-exception-handler error
    error-object? error-object-message error-object-irritants
    define-record-type
    boolean? boolean=? not eq? eqv? equal? procedure? apply map for-each
    values call-with-values call/cc call-with-current-continuation dynamic-wind
    pair? cons car cdr caar cadr cdar cddr caaar caadr cadar caddr
    cdaar cdadr cddar cdddr caaaar caaadr caadar caaddr cadaar cadadr
    caddar cadddr cdaaar cdaadr cdadar cdaddr cddaar cddadr cdddar cddddr
    set-car! set-cdr! null? list? list length append reverse list-tail list-ref
    memq memv member assq assv assoc
    filter find for-all exists fold-left fold-right partition remp remove remv remq
    symbol? symbol=? symbol->string string->symbol
    number? complex? real? rational? integer? exact? inexact? exact inexact
    = < > <= >= + - * / zero? positive? negative? odd? even? max min abs
    gcd lcm numerator denominator floor ceiling truncate round rationalize
    number->string string->number expt sqrt exp log sin cos tan asin acos atan
    finite? infinite? nan? real-part imag-part magnitude angle make-rectangular make-polar
    div mod div-and-mod
    char? char=? char<? char>? char<=? char>=? char-ci=? char-ci<? char-ci>?
    char-ci<=? char-ci>=? char-alphabetic? char-numeric? char-whitespace?
    char-upper-case? char-lower-case? char-upcase char-downcase char-foldcase
    char->integer integer->char
    string? make-string string string-length string-ref string-set!
    string=? string<? string>? string<=? string>=? string-ci=? string-ci<?
    string-ci>? string-ci<=? string-ci>=? substring string-append string->list
    list->string string-copy string-fill! string-for-each string-upcase string-downcase
    string-foldcase string-titlecase string-hash
    vector? make-vector vector vector-length vector-ref vector-set! vector->list
    list->vector vector-fill! vector-map vector-for-each
    input-port? output-port? port? current-input-port current-output-port
    current-error-port open-input-string open-output-string get-output-string
    open-input-file open-output-file close-input-port close-output-port
    call-with-input-file call-with-output-file call-with-port
    read read-char peek-char eof-object? eof-object char-ready?
    write display write-char newline flush-output-port
    get-char lookahead-char put-char put-string get-string-all
    open-string-input-port call-with-string-output-port
    file-exists? delete-file
    assertion-violation syntax-violation
    )
  (import (scheme base) (scheme cxr) (scheme char) (scheme inexact)
          (scheme complex) (scheme read) (scheme write) (scheme file)
          (only (srfi 1) filter find partition fold fold-right remove)
          (only (srfi 13) string-titlecase string-hash))
  (begin
    (define (for-all pred . lists) (apply every-local pred lists))
    (define (every-local pred . lists)
      (if (null? (car lists)) #t
          (let ((v (apply pred (map car lists))))
            (if (or (not v) (null? (cdar lists))) v
                (apply every-local pred (map cdr lists))))))
    (define (exists pred . lists)
      (and (not (null? (car lists)))
           (or (apply pred (map car lists))
               (apply exists pred (map cdr lists)))))
    (define (fold-left proc seed . lists)
      (apply fold (lambda args
                    (apply proc (cons (car (reverse args))
                                      (reverse (cdr (reverse args))))))
             seed lists))
    (define remp remove)
    (define (remv x xs) (remove (lambda (y) (eqv? x y)) xs))
    (define (remq x xs) (remove (lambda (y) (eq? x y)) xs))
    (define (div x y) (if (positive? y) (floor (/ x y)) (ceiling (/ x y))))
    (define (mod x y) (- x (* y (div x y))))
    (define (div-and-mod x y) (values (div x y) (mod x y)))
    (define get-char read-char)
    (define lookahead-char peek-char)
    (define (put-char port ch) (write-char ch port))
    (define (put-string port str) (display str port))
    (define (get-string-all port)
      (let loop ((chars '()))
        (let ((ch (read-char port)))
          (if (eof-object? ch) (list->string (reverse chars))
              (loop (cons ch chars))))))
    (define open-string-input-port open-input-string)
    (define (call-with-string-output-port proc)
      (let ((port (open-output-string)))
        (proc port)
        (get-output-string port)))
    (define (assertion-violation who msg . irritants)
      (apply error msg who irritants))
    (define (syntax-violation who msg form . subform)
      (apply error msg who form subform))))
