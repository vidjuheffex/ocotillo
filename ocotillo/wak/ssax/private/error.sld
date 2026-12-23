;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (wak ssax private error)
  (export make-errorer)
  (import (scheme base) (scheme write))
  (begin
    (define (make-errorer who)
      (lambda (msg . more)
        (let ((port (open-output-string)))
          (for-each (lambda (x) (display x port)) (cons msg more))
          (error (get-output-string port) who))))))
