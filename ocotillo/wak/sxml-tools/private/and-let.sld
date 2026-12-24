(define-library (wak sxml-tools private and-let)
  (export and-let*)
  (import (scheme base))
  (begin
    (define-syntax and-let*
      (syntax-rules ()
        ((_ () body ...) (begin #t body ...))
        ((_ ((name expr) rest ...) body ...)
         (let ((name expr))
           (and name (and-let* (rest ...) body ...))))
        ((_ ((expr) rest ...) body ...)
         (and expr (and-let* (rest ...) body ...)))
        ((_ (name rest ...) body ...)
         (and name (and-let* (rest ...) body ...)))))))
