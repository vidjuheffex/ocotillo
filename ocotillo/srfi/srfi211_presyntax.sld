;;> Presyntax allows both symbols and syntax identifiers in the same tree.
;;> Ocotillo already represents compound syntax as ordinary pairs and vectors,
;;> so unwrapping leaves the object and its identifiers intact.
(define-library (srfi 211 presyntax)
  (export (rename identifier? preidentifier?)
          (rename identifier->symbol preidentifier->symbol)
          (rename syntax->datum presyntax->datum)
          unwrap-presyntax)
  (import (scheme base)
          (only (srfi 211 explicit-renaming) identifier?)
          (only (srfi 211 low-level) identifier->symbol)
          (only (srfi 211 syntax-case) syntax->datum))
  (begin
    (define (unwrap-presyntax object) object)))
