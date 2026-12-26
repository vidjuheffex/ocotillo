;; Token readers used by the SSAX parser.
(define-library (ssax private input-parse)
  (export peek-next-char assert-curr-char skip-until skip-while next-token next-token-of)
  (import (scheme base) (ssax raise))
  (begin
    (define (peek-next-char port)
      (read-char port)
      (peek-char port))

    (define (assert-curr-char expected comment port)
      (let ((c (read-char port)))
        (if (memv c expected) c
            (parser-error port "Wrong character " c " " comment))))

    (define (skip-until chars port)
      (let loop ((c (read-char port)))
        (cond ((memv c chars) c)
              ((eof-object? c) (parser-error port "Unexpected EOF while skipping until " chars))
              (else (loop (read-char port))))))

    (define (skip-while chars port)
      (let loop ((c (peek-char port)))
        (if (memv c chars) (loop (peek-next-char port)) c)))

    (define (next-token prefix breaks comment port)
      (skip-while prefix port)
      (next-token-of
        (lambda (c)
          (cond ((memv c breaks) #f)
                ((eof-object? c)
                 (and (not (memq '*EOF* breaks))
                      (parser-error port "EOF while reading a token " comment)))
                (else c)))
        port))

    (define (next-token-of accept port)
      (let ((out (open-output-string)))
        (let loop ((c (accept (peek-char port))))
          (if c
              (begin (write-char c out) (read-char port) (loop (accept (peek-char port))))
              (get-output-string out)))))))
