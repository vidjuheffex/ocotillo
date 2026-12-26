;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (ssax private to-html-ext)
  (export
    make-header
    make-navbar
    make-footer
    universal-conversion-rules
    universal-protected-rules
    alist-conv-rules
    find-Header
    generic-web-rules)
  (import (except (scheme base) error) (scheme cxr) (scheme file)
          (ssax private to-html)
          (ssax tree-trans)
          (ssax private error)
          (ssax private output)
          (ssax private misc)
          (ssax private util))
  (cond-expand
    ((library (srfi 170))
     (import (only (srfi 170) file-info file-info:size))
     (begin
       (define (OS:file-length filename)
         (and (file-exists? filename) (file-info:size (file-info filename #t))))))
    (else
     (begin
       (define (OS:file-length filename)
         (and (file-exists? filename)
              (call-with-port (open-binary-input-file filename)
                (lambda (port)
                  (let loop ((size 0))
                    (let ((chunk (read-bytevector 8192 port)))
                      (if (eof-object? chunk) size
                          (loop (+ size (bytevector-length chunk)))))))))))))
  (begin
    (define error (make-errorer "(ssax private to-html-ext)"))
    (define (assert condition)
      (or condition (error "Assertion failed"))))
  (include "ssax/private/SXML-to-HTML-ext.scm"))
