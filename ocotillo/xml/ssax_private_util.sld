;; R7RS adaptation of SSAX utility procedures.
(define-library (ssax private util)
  (export RES-NAME->SXML make-char-quotator string-whitespace?)
  (import (scheme base) (scheme char) (only (srfi 152) string-every))
  (begin
    (define (string-whitespace? str) (string-every char-whitespace? str))
    (define (RES-NAME->SXML name)
      (string->symbol
        (string-append (symbol->string (car name)) ":" (symbol->string (cdr name)))))
    (define (make-char-quotator rules)
      (lambda (str)
        (let ((len (string-length str)))
          (let loop ((i 0) (start 0) (parts '()))
            (if (= i len)
                (if (null? parts) str
                    (reverse (if (< start len) (cons (substring str start len) parts) parts)))
                (let ((rule (assv (string-ref str i) rules)))
                  (if rule
                      (loop (+ i 1) (+ i 1)
                            (cons (cdr rule) (if (< start i) (cons (substring str start i) parts) parts)))
                      (loop (+ i 1) start parts))))))))))
