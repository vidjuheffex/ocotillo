;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (ssax private look-for-str)
  (export MISCIO:find-string-from-port? find-string-from-port?)
  (import (scheme base) (ssax private misc))
  (include "ssax/private/look-for-str.scm"))
