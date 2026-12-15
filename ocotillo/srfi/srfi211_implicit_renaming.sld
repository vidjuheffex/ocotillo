;;> An implicit-renaming transformer receives the form, an injection procedure
;;> and a binding comparison procedure. Symbols in the result and in comparisons
;;> refer to the definition site. Inject a name to refer to the use site.
(define-library (srfi 211 implicit-renaming)
  (export ir-macro-transformer)
  (import (scheme base)
          (only (srfi 211 explicit-renaming) er-macro-transformer)
          (only (srfi 211 syntax-case) datum->syntax))
  (begin
    (define (ir-macro-transformer proc)
      (unless (procedure? proc)
        (error "ir-macro-transformer expects a procedure" proc))
      (er-macro-transformer
        (lambda (form rename compare)
          ;; An assignment's keyword is its target, even when another macro
          ;; introduced set! in a different lexical context.
          (define keyword
            (cond ((not (pair? form)) form)
                  ((compare (car form) (rename 'set!)) (cadr form))
                  (else (car form))))
          (define (inject datum) (datum->syntax keyword datum))
          (define (same? a b) (compare (rename a) (rename b)))
          (let ((result (proc form inject same?)))
            ;; SRFI 213 re-enters a transformer through a unary procedure.
            ;; Apply definition-site renaming to both lookup and final output.
            (if (procedure? result)
                (lambda (lookup)
                  (rename (result (lambda (id key)
                                    (lookup (rename id) (rename key))))))
                (rename result))))))))
