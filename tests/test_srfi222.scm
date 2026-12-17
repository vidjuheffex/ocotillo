(import (scheme base) (srfi 64) (srfi 222))
(include "srfi222/srfi-222-test.scm")

(test-group "SRFI 222 edge cases"
  (define empty (make-compound))
  (define parts (make-compound empty #f (make-compound 'a empty 'b) 'a))
  (define (identity x) x)

  (test-assert (cond-expand ((and srfi-222 (library (srfi 222))) #t) (else #f)))
  (test-assert (compound? empty))
  (test-equal 0 (compound-length empty))
  (test-equal '(#f a b a) (compound-subobjects parts))
  (test-equal '(()) (compound-subobjects '()))
  (test-equal #f (compound-ref #f 0))
  (test-error "empty compound" #t (compound-ref empty 0))
  (test-error "negative index" #t (compound-ref parts -1))
  (test-error "past end" #t (compound-ref parts 4))
  (test-error "ordinary value" #t (compound-ref 'a 1))
  (test-error "inexact index" #t (compound-ref parts 0.0))

  (let* ((item (list 'original))
         (obj (make-compound item 'b))
         (copy (compound-subobjects obj)))
    (set-car! copy 'replacement)
    (set-cdr! copy '())
    (test-eq "preserve element identity" item (compound-ref obj 0))
    (test-equal "protect the sequence" (list item 'b) (compound-subobjects obj)))

  (test-equal "map flattens a compound even for a plain input" '(#f a b a)
    (compound-subobjects (compound-map (lambda (_) parts) 'plain)))
  (test-eq "map->list preserves compound results" parts
    (car (compound-map->list (lambda (_) parts) 'plain)))
  (test-equal "filter preserves order and duplicates" '(a b a)
    (compound-subobjects (compound-filter symbol? parts)))
  (test-assert (compound? (compound-filter symbol? 1)))
  (test-eq "a predicate's truthy result becomes a boolean" #t
    (compound-predicate (lambda (v) (and (symbol? v) 'found)) parts))
  (test-eq "a false subobject can match" #t (compound-predicate not parts))
  (test-eq "the whole compound takes priority" parts
    (compound-access (lambda (_) #t) identity 'missing parts))
  (test-eq "false accessor results do not trigger the default" #f
    (compound-access symbol? (lambda (_) #f) 'missing parts))
  (test-eq "empty compound default" 'missing
    (compound-access symbol? identity 'missing empty))
  (test-eq "stop at the first match" 'a
    (compound-access (lambda (v)
                       (if (eq? v 'b) (error "searched past a match") (symbol? v)))
                     identity 'missing parts)))
