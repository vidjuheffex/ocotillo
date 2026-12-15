;; Adapted from tests/srfi-212-tests.sch at e01554bc4bb9c013071af5ad132789a55b071aaa.
;; Copyright © Marc Nieper-Wißkirchen (2020).

;; Permission is hereby granted, free of charge, to any person
;; obtaining a copy of this software and associated documentation files
;; (the "Software"), to deal in the Software without restriction,
;; including without limitation the rights to use, copy, modify, merge,
;; publish, distribute, sublicense, and/or sell copies of the Software,
;; and to permit persons to whom the Software is furnished to do so,
;; subject to the following conditions:

;; The above copyright notice and this permission notice (including the
;; next paragraph) shall be included in all copies or substantial
;; portions of the Software.

;; THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
;; EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
;; MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
;; NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS
;; BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
;; ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
;; CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
;; SOFTWARE.

(import (scheme base)
        (scheme eval)
        (scheme repl)
        (srfi 211 syntax-case)
        (srfi 188)
        (srfi 212)
        (srfi 64))

(eval '(import (srfi 212)) (interaction-environment))

(test-begin "SRFI 212")
(test-assert (cond-expand ((and srfi-212 (library (srfi 212))) #t) (else #f)))

(test-equal '(2 1)
  (let* ()
    (define *important-global-variable* '())
    (define (setup!)
      (alias ls *important-global-variable*)
      (set! ls (cons 1 ls))
      (set! ls (cons 2 ls)))
    (setup!)
    *important-global-variable*))

;; SRFI 212 actually specifies that an unbound target is an error.
;; Evaluate an invalid form separately so the suite itself compiles.
(test-error (eval '(let () (alias x y) x)
                  (environment '(scheme base) '(srfi 212))))

(test-assert (let ((y +))
               (alias x y)
               (let ((y *))
                 (not (free-identifier=? #'x #'y)))))

(test-assert (let ((y +))
               (alias x y)
               (not (bound-identifier=? #'x #'y))))

(test-error
  (eval '(let ((y +))
           (alias x y)
           (define y *)
           x)
        (environment '(scheme base) '(srfi 212))))

(test-equal '(list 3 4)
  (let* ()
    (alias inject unquote)
    `(list (inject (+ 1 2)) 4)))

(test-equal 3
  (let ((y 1))
      (let-syntax ((inject-y
                   (syntax-rules ()
                     ((inject-y x) (alias x y)))))
        (let ((y 2))
          (inject-y x)
          (set! x (* 3 x)))
        y)))

(test-equal '(a pear)
  (syntax-case #'pear ()
    (pvar
     (let* ()
       (alias fruit pvar)
       (syntax->datum #'(a fruit))))))

(test-equal '((1 2) () (3))
  (syntax-case #'((1 2) () (3)) ()
    (((x ...) ...)
     (let ()
       (alias y x)
       (alias z y)
       #'((z ...) ...)))))
(test-equal '(a pear)
  (with-syntax ((p #'pear))
    (splicing-let-syntax () (alias fruit p))
    (let ((p 1)) (syntax->datum #'(a fruit)))))
(test-equal 42
  (let ()
    (splicing-let-syntax ((local (syntax-rules () ((_) 42))))
      (alias public local))
    (public)))
(splicing-let-syntax ((local (syntax-rules () ((_) 42))))
  (alias s212-public local))
(test-equal 42 (s212-public))
(test-end)

(test-begin "alias bindings")
(define s212-value 1)
(alias s212-other s212-value)
(set! s212-other 2)
(test-equal 2 s212-value)
(set! s212-value 3)
(test-equal 3 s212-other)
(alias s212-if if)
(test-equal 42 (s212-if #t 42 #f))
(test-equal '(2 3)
  (let ((x 1))
    (alias y x)
    (set! y 2)
    (list x (let ((x 3)) x))))
(test-equal 42
  (let ((x 0))
    (alias y x)
    (alias z y)
    (set! z 42)
    x))
(test-end)

(test-begin "syntax alias identity")
(import (srfi 139))
(define-syntax-parameter s212-parameter
  (syntax-rules () ((_) 1)))
(alias s212-parameter-alias s212-parameter)
(test-equal 2
  (syntax-parameterize ((s212-parameter-alias
                          (syntax-rules () ((_) 2))))
    (s212-parameter)))
(test-equal 1 (s212-parameter-alias))
(test-equal 42
  (let ((x 0))
    (alias set set!)
    (alias y x)
    (set y 42)
    y))
(test-end)
