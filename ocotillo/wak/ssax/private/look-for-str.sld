;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (wak ssax private look-for-str)
  (export MISCIO:find-string-from-port? find-string-from-port?)
  (import (scheme base) (wak ssax private misc))
  (include "look-for-str.scm"))
