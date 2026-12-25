;; Copyright (c) 2001 Olin Shivers
;; BSD-3-clause; see private/LICENSE.
;; Adapted from WAK Common private/let-optionals.sls.
;; Upstream revision 353719d22054a0dc604c7d81b036b74432477de6.
(define-library (sxml private let-optionals)
  (export let-optionals*)
  (import (scheme base))
  (begin
    (define-syntax let-optionals*
      (syntax-rules ()
        ((_ arg (opt-clause ...) body ...)
         (let ((rest arg))
           (%let-optionals* rest (opt-clause ...) body ...)))))
    (define-syntax %let-optionals*
      (syntax-rules ()
        ((_ arg (((var ...) xparser) opt-clause ...) body ...)
         (call-with-values (lambda () (xparser arg))
           (lambda (rest var ...)
             (%let-optionals* rest (opt-clause ...) body ...))))
        ((_ arg ((var default) opt-clause ...) body ...)
         (call-with-values
           (lambda () (if (null? arg) (values default '())
                          (values (car arg) (cdr arg))))
           (lambda (var rest)
             (%let-optionals* rest (opt-clause ...) body ...))))
        ((_ arg ((var default test) opt-clause ...) body ...)
         (call-with-values
           (lambda ()
             (if (null? arg) (values default '())
                 (let ((var (car arg)))
                   (if test (values var (cdr arg))
                       (error "arg failed LET-OPT test" var)))))
           (lambda (var rest)
             (%let-optionals* rest (opt-clause ...) body ...))))
        ((_ arg ((var default test supplied?) opt-clause ...) body ...)
         (call-with-values
           (lambda ()
             (if (null? arg) (values default #f '())
                 (let ((var (car arg)))
                   (if test (values var #t (cdr arg))
                       (error "arg failed LET-OPT test" var)))))
           (lambda (var supplied? rest)
             (%let-optionals* rest (opt-clause ...) body ...))))
        ((_ arg (rest) body ...)
         (let ((rest arg)) body ...))
        ((_ arg () body ...)
         (if (null? arg) (let () body ...)
             (error "Too many arguments in let-opt" arg)))))))
