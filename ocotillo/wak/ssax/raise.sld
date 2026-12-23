;; Copyright 2009 Derick Eddington. MIT-style license in LICENSE.
(define-library (wak ssax raise)
  (export parser-error ssax:warn)
  (import (scheme base) (scheme write))
  (begin
    (define (message msg more)
      (let ((port (open-output-string)))
        (for-each (lambda (x) (display x port)) (cons msg more))
        (get-output-string port)))
    (define (parser-error port msg . more)
      (error (message msg more) 'ssax:parser port))
    ;; R7RS has no standard non-serious warning condition.
    ;; Report warnings without interrupting the parser.
    (define (ssax:warn port msg . more)
      (display "ssax: " (current-error-port))
      (display (message msg more) (current-error-port))
      (newline (current-error-port)))))
