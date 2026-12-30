(import (scheme base))

(define (approximate x)
  (guard (e ((read-error? e) "read") ((file-error? e) "file")
            ((error-object? e) "domain"))
    (number->string (rationalize x 1/10))))

(string-append (approximate (exact .3)) " " (approximate #f))
