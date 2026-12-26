(import (scheme base) (ssax private util))
(unless (string-whitespace? " \t") (error "whitespace"))
(unless (equal? ((make-char-quotator '((#\& . "&amp;"))) "a&b") '("a" "&amp;" "b")) (error "quote"))
