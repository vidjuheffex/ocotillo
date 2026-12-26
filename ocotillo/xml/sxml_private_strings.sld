;; Common string operations for the eager, context-aware and lazy XPath engines.
(define-library (sxml private strings)
  (export substring? normalize-xml-space)
  (import (scheme base)
          (only (srfi 13) string-tokenize string-join)
          (only (srfi 14) char-set-complement list->char-set)
          (only (srfi 152) string-contains)
          (only (sxml xpath-parser) sxml:whitespace))
  (begin
    (define (substring? pattern str) (string-contains str pattern))
    ;; XPath collapses only XML whitespace, preserving nonbreaking spaces.
    (define token-chars (char-set-complement (list->char-set sxml:whitespace)))
    (define (normalize-xml-space str)
      (string-join (string-tokenize str token-chars) " "))))
