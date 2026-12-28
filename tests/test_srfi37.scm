(import (scheme base) (srfi 37) (srfi 64))
(test-group "SRFI 37"
  (define (collect opt name arg acc) (cons (list name arg) acc))
  (define options (list (option '(#\v "verbose") #f #f collect)
                        (option '(#\o "out") #t #f collect)))
  (test-equal '(("-x") ("out" "file") (#\v #f) (#\v #f))
    (args-fold '("-vv" "--out=file" "--" "-x") options collect
               (lambda (arg acc) (cons (list arg) acc)) '())))
