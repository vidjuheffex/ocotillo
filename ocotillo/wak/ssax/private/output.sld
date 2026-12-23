;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (wak ssax private output)
  (export cout cerr nl)
  (import (scheme base) (scheme write))
  (include "output.scm"))
