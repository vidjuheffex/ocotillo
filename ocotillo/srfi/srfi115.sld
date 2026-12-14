;;> Scheme regular expressions, using the portable Chibi Thompson NFA.
;;> The core handles SREs and numbered/named captures without depending
;;> on Python re. Character-set expressions use SRFI 14, with simple
;;> Unicode 17 case folds and UAX #29 grapheme boundary data.
;;> Optional patterns use a capture-aware work list, with numbered/named
;;> backreferences, ordered lazy forks, and fixed-width look-behind.
;;> Nonstandard list captures are not supported in extended patterns.
;;> Unicode character sets use the host character database.
(define-library (srfi 115)
  (export regexp regexp? valid-sre? rx regexp->sre char-set->sre regexp-matches regexp-matches? regexp-search regexp-replace regexp-replace-all regexp-match->list regexp-fold regexp-extract regexp-split regexp-partition regexp-match? regexp-match-count regexp-match-submatch regexp-match-submatch-start regexp-match-submatch-end)
  (import (scheme base) (scheme cxr) (scheme char)
          (srfi 14) (srfi 69) (srfi 151) (only (srfi 1) any)
          (rename (only ocotillo.runtime.regexp_support
                        snapshot check_bounds validate_tree ci_set charset_sre grapheme_boundary unicode_control backref_end)
                  (snapshot regexp-snapshot)
                  (check_bounds check-regexp-bounds)
                  (validate_tree validate-regexp-tree)
                  (ci_set regexp-ci-set)
                  (charset_sre regexp-charset-sre)
                  (grapheme_boundary regexp-grapheme-boundary)
                  (unicode_control regexp-unicode-control)
                  (backref_end regexp-backref-end)))
  (begin
    (define %char-set:letter (char-set-intersection char-set:ascii char-set:letter))
    (define %char-set:lower-case (char-set-intersection char-set:ascii char-set:lower-case))
    (define %char-set:upper-case (char-set-intersection char-set:ascii char-set:upper-case))
    (define %char-set:digit (char-set-intersection char-set:ascii char-set:digit))
    (define %char-set:letter+digit (char-set-intersection char-set:ascii char-set:letter+digit))
    (define %char-set:punctuation (char-set-intersection char-set:ascii char-set:punctuation))
    (define %char-set:symbol (char-set-intersection char-set:ascii char-set:symbol))
    (define %char-set:graphic (char-set-intersection char-set:ascii char-set:graphic))
    (define %char-set:whitespace (char-set-intersection char-set:ascii char-set:whitespace))
    (define %char-set:printing (char-set-intersection char-set:ascii char-set:printing))
    (define %char-set:iso-control (char-set-intersection char-set:ascii char-set:iso-control))
    ;; Ocotillo strings use scalar indices, not byte cursors.
    (define (string-start-arg s o) (if (pair? o) (car o) 0))
    (define (string-end-arg s o) (if (and (pair? o) (car o)) (car o) (string-length s)))
    (define string-cursor? exact-integer?)
    (define string-cursor=? =)
    (define string-cursor<? <)
    (define string-cursor<=? <=)
    (define string-cursor>? >)
    (define string-cursor>=? >=)
    (define string-cursor-ref string-ref)
    (define (string-cursor-next s i) (+ i 1))
    (define (string-cursor-prev s i) (- i 1))
    (define substring-cursor substring)
    (define (string-cursor->index str off) off)
    (define (string-index->cursor str i) i)
    (define (string-concatenate ls) (apply string-append ls))
    (define (string-concatenate-reverse ls) (string-concatenate (reverse ls))))
  (include "115.nfa.scm"))
