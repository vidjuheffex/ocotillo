;; Written 1995 by Oleg Kiselyov; modified 1996 by A. Jaffer.
;; Public domain.
;; Sequential port search with backtracking over matched prefixes.
(define (MISCIO:find-string-from-port? str <input-port> . max-no-char)
  (set! max-no-char (if (null? max-no-char) #f (car max-no-char)))
  (letrec
      ((no-chars-read 0)
       (my-peek-char
        (lambda () (and (or (not max-no-char) (< no-chars-read max-no-char))
                        (let ((c (peek-char <input-port>)))
                          (if (eof-object? c) #f c)))))
       (next-char (lambda () (read-char <input-port>)
                    (set! no-chars-read (inc no-chars-read))))
       (match-1st-char
        (lambda ()
          (let ((c (my-peek-char)))
            (if (not c) #f
                (begin (next-char)
                       (if (char=? c (string-ref str 0))
                           (match-other-chars 1)
                           (match-1st-char)))))))
       (match-other-chars
        (lambda (pos-to-match)
          (if (>= pos-to-match (string-length str))
              no-chars-read
              (let ((c (my-peek-char)))
                (and c
                     (if (not (char=? c (string-ref str pos-to-match)))
                         (backtrack 1 pos-to-match)
                         (begin (next-char)
                                (match-other-chars (inc pos-to-match)))))))))
       (backtrack
        (lambda (i matched-substr-len)
          (let ((j (- matched-substr-len i)))
            (if (<= j 0)
                (match-1st-char)
                (let loop ((k 0))
                  (if (>= k j)
                      (match-other-chars j)
                      (if (char=? (string-ref str k)
                                  (string-ref str (+ i k)))
                          (loop (inc k))
                          (backtrack (inc i) matched-substr-len)))))))))
    (match-1st-char)))
(define find-string-from-port? MISCIO:find-string-from-port?)
