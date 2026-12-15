;;> SRFI 211 fixes the exports but leaves the semantics open. Ocotillo follows
;;> MIT/GNU Scheme's syntactic closure conventions. SC receives the use
;;> environment and closes output at the definition. RSC reverses those roles.
(define-library (srfi 211 syntactic-closures)
  (export sc-macro-transformer rsc-macro-transformer make-syntactic-closure
          close-syntax capture-syntactic-environment identifier? identifier=?
          make-synthetic-identifier)
  (import (scheme base)
          (only (srfi 211 explicit-renaming) identifier?)
          (only (srfi 211 low-level) generate-identifier identifier->symbol)
          (rename (only ocotillo.lang.syntactic_closures
                        sc-macro-transformer rsc-macro-transformer
                        make-syntactic-closure capture-syntactic-environment
                        sc-identifier-eq)
                  (sc-identifier-eq identifier=?)))
  (begin
    (define (close-syntax form environment)
      (make-syntactic-closure environment '() form))
    (define (make-synthetic-identifier id)
      (generate-identifier (identifier->symbol id)))))
