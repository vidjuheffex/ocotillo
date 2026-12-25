;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (ssax private define-opt)
  (export define-opt)
  (import (except (scheme base) error) (ssax private error))
  (begin (define error (make-errorer "(ssax private define-opt)")))
  (include "ssax/private/define-opt.scm"))
