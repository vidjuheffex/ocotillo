;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (wak ssax private define-opt)
  (export define-opt)
  (import (except (scheme base) error) (wak ssax private error))
  (begin (define error (make-errorer "(wak ssax private define-opt)")))
  (include "define-opt.scm"))
