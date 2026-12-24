(define-library (frameclock)
  (export timecode)
  (import (scheme base))
  (begin
    (define (pad n)
      (string-append (if (< n 10) "0" "") (number->string n)))

    (define (timecode frames)
      (unless (and (exact-integer? frames) (>= frames 0))
        (error "expected a nonnegative frame count" frames))
      (let* ((seconds (quotient frames 24))
             (minutes (quotient seconds 60)))
        (string-append (pad (quotient minutes 60)) ":"
                       (pad (remainder minutes 60)) ":"
                       (pad (remainder seconds 60)) ":"
                       (pad (remainder frames 24)))))))
