;;> Lazy sequences are ordinary Scheme pairs with a generator in the unrealized tail.
;;> Forcing a tail patches the same pair, so all references share the realized values.
;;> The first element is obtained at construction, as specified by SRFI 127.
;;> The implementation reuses SRFI 158 generator concatenation.
(define-library (srfi 127)
  (export generator->lseq lseq? lseq=? lseq-car lseq-first lseq-cdr lseq-rest lseq-ref lseq-take lseq-drop lseq-realize lseq->generator lseq-length lseq-append lseq-zip lseq-map lseq-for-each lseq-filter lseq-remove lseq-find lseq-find-tail lseq-take-while lseq-drop-while lseq-any lseq-every lseq-index lseq-member lseq-memq lseq-memv)
  (import (scheme base) (scheme case-lambda) (only (srfi 158) gappend))
  (include "127.lseqs.scm"))
