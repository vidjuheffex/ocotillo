(import (scheme base) (scheme cxr) (scheme eval) (srfi 64)
        (srfi 211 syntactic-closures) (srfi 211 variable-transformer)
        (prefix (srfi 211 presyntax) pre:) (srfi 213))

(test-begin "SRFI 211 syntactic closures")
(test-assert (cond-expand ((library (srfi 211 syntactic-closures)) #t) (else #f)))
(test-assert (eq? identifier? pre:preidentifier?))
(test-assert (identifier? 'name))
(test-assert (not (identifier? 1)))
(test-error (sc-macro-transformer 1))
(test-error (rsc-macro-transformer #f))
(test-error (capture-syntactic-environment 1))
(test-error (make-syntactic-closure #f '() 'x))
(test-error (identifier=? #f 'x #f 'x))
(test-error (make-synthetic-identifier 1))

(define outer 10)
(define-syntax sc-read
  (sc-macro-transformer
    (lambda (form use)
      (list 'list 'outer (close-syntax (cadr form) use)))))
(define-syntax rsc-read
  (rsc-macro-transformer
    (lambda (form definition)
      (list (close-syntax 'list definition)
            (close-syntax 'outer definition) (cadr form)))))
(test-equal '(10 20) (let ((list #f) (outer 20)) (sc-read outer)))
(test-equal '(10 20) (let ((list #f) (outer 20)) (rsc-read outer)))
(define-syntax sc-generated
  (syntax-rules () ((_ value) (let ((private value)) (sc-read private)))))
(test-equal '(10 41) (let ((private 3)) (sc-generated 41)))

;; Only the exempted name should refer to the generated binding.
(define-syntax sc-bind
  (sc-macro-transformer
    (lambda (form use)
      (let ((id (cadr form)))
        `(let ((,id ,(close-syntax (caddr form) use)) (other #f))
           ,(make-syntactic-closure use (list id) (cadddr form)))))))
(test-equal 12 (let ((other 5) (n 6)) (sc-bind n (+ n 1) (+ n other))))

;; Capture runs after the generated let has introduced its variable.
(define-syntax sc-nested
  (sc-macro-transformer
    (lambda (form use)
      `(let ((outer 99))
         ,(capture-syntactic-environment
            (lambda (inner)
              `(let ((outer 17))
                 (list ,(close-syntax 'outer inner) outer
                       ,(identifier=? inner 'outer use 'outer)))))))))
(test-equal '(99 17 #f) (sc-nested))
(define-syntax sc-same
  (sc-macro-transformer
    (lambda (form use)
      (capture-syntactic-environment
        (lambda (definition) (identifier=? definition 'outer use 'outer))))))
(test-assert (sc-same))
(test-assert (not (let ((outer 10)) (sc-same))))

(define-syntax sc-fresh
  (sc-macro-transformer
    (lambda (form env)
      (let* ((a (make-synthetic-identifier 'x))
             (b (make-synthetic-identifier a)))
        `(let ((,a 1) (,b 2))
           (list ,a ,b ,(identifier? a) ,(identifier=? env a env b)))))))
(test-equal '(1 2 #t #f) (sc-fresh))

(define-syntax sc-place
  (make-variable-transformer
    (sc-macro-transformer
      (lambda (form use)
        (if (identifier? form) (close-syntax 'cell use)
            (list 'set! (close-syntax 'cell use) (close-syntax (caddr form) use)))))))
(test-equal 8 (let ((cell 1)) (set! sc-place (+ cell 7)) sc-place))

(define key #f)
(define-property outer key 51)
(define-syntax sc-properties
  (sc-macro-transformer
    (lambda (form use)
      (capture-syntactic-environment
        (lambda (definition)
          (capture-lookup
            (lambda (lookup)
              (list 'list (lookup use 'outer definition 'key)
                    (lookup use 'outer use 'key)))))))))
(test-equal '(51 51) (sc-properties))
(test-equal '(51 #f) (let ((key #f)) (sc-properties)))
(define-syntax rsc-property
  (rsc-macro-transformer
    (lambda (form definition)
      (capture-lookup
        (lambda (lookup) (lookup definition 'outer definition 'key))))))
(test-equal 51 (let ((outer 0) (key #f)) (rsc-property)))
(test-end)
