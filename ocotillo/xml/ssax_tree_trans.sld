;; Copyright 2009 Derick Eddington.  My MIT-style license is in the file named
;; LICENSE from the original collection this file is distributed with.

(define-library (ssax tree-trans)
  (export
    SRV:send-reply
    pre-post-order
    post-order
    foldts
    replace-range)
  (import (scheme base) (scheme cxr)
          (only (sxml fragments) SRV:send-reply))
  (include "ssax/private/SXML-tree-trans.scm"))
