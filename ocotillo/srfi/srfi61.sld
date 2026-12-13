;;> Generalized cond with a multiple-value generator and guard.
(define-library (srfi 61)
  (export (rename generalized-cond cond))
  (import (scheme base))
  (begin
    (define-syntax generalized-cond
      (syntax-rules (else =>)
        ((_ (else first rest ...))
         (if #t (begin first rest ...)))
        ((_ (test => receiver) more ...)
         (let ((result test))
           (cond-next result (receiver result) more ...)))
        ((_ (producer guard => receiver) more ...)
         (call-with-values (lambda () producer)
           (lambda results
             (cond-next (apply guard results)
                        (apply receiver results) more ...))))
        ((_ (test) more ...)
         (let ((result test))
           (cond-next result result more ...)))
        ((_ (test first rest ...) more ...)
         (cond-next test (begin first rest ...) more ...))))
    (define-syntax cond-next
      (syntax-rules ()
        ((_ test consequent) (if test consequent))
        ((_ test consequent first rest ...)
         (if test consequent (generalized-cond first rest ...)))))))
