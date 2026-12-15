;;> Legacy, unhygienic macros for compatibility. A Lisp transformer sees the
;;> entire use as a datum. Symbols in its result refer to the caller's scope.
;;> Prefer hygienic macros for new code.
(define-library (srfi 211 define-macro)
  (export define-macro lisp-transformer)
  (import (scheme base)
          (only (srfi 211 explicit-renaming) er-macro-transformer)
          (only (srfi 211 presyntax) presyntax->datum))
  (begin
    (define (lisp-transformer proc)
      (unless (procedure? proc)
        (error "lisp-transformer expects a procedure" proc))
      (er-macro-transformer
        (lambda (form rename compare)
          (proc (presyntax->datum form)))))

    (define-syntax define-macro
      (syntax-rules ()
        ((_ (keyword . formals) body1 body ...)
         (define-syntax keyword
           (lisp-transformer
             (lambda (form)
               (apply (lambda formals body1 body ...) (cdr form))))))
        ((_ keyword transformer)
         (define-syntax keyword (lisp-transformer transformer)))))))
