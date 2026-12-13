;;> Specialize arguments of a procedure; cute captures fixed expressions once.
(define-library (srfi 26)
  (export cut cute)
  (import (scheme base))
  (begin
    (define-syntax cut
      (syntax-rules ()
        ((_ first rest ...) (cut-slots () () first rest ...))))
    (define-syntax cut-slots
      (syntax-rules (<> <...>)
        ((_ (formal ...) (proc arg ...))
         (lambda (formal ...) (proc arg ...)))
        ((_ (formal ...) (proc arg ...) <...>)
         (lambda (formal ... . tail) (apply proc arg ... tail)))
        ((_ (formal ...) (arg ...) <> rest ...)
         (cut-slots (formal ... slot) (arg ... slot) rest ...))
        ((_ (formal ...) (arg ...) expression rest ...)
         (cut-slots (formal ...) (arg ... expression) rest ...))))
    (define-syntax cute
      (syntax-rules ()
        ((_ first rest ...) (cute-slots () () () first rest ...))))
    (define-syntax cute-slots
      (syntax-rules (<> <...>)
        ((_ (formal ...) (binding ...) (proc arg ...))
         (let (binding ...) (lambda (formal ...) (proc arg ...))))
        ((_ (formal ...) (binding ...) (proc arg ...) <...>)
         (let (binding ...)
           (lambda (formal ... . tail) (apply proc arg ... tail))))
        ((_ (formal ...) (binding ...) (arg ...) <> rest ...)
         (cute-slots (formal ... slot) (binding ...) (arg ... slot) rest ...))
        ((_ (formal ...) (binding ...) (arg ...) expression rest ...)
         (cute-slots (formal ...) (binding ... (saved expression))
                     (arg ... saved) rest ...))))))
