;; Copyright 2009 Derick Eddington. MIT-style license in ../LICENSE.
(define-library (ssax private output)
  (export cout cerr nl)
  (import (scheme base) (scheme write))
  (include "ssax/private/output.scm"))
