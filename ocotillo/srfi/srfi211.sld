;;> The composite library re-exports all eleven macro libraries under their
;;> SRFI 211 names. \code{identifier?} recognizes syntax identifiers and
;;> \code{preidentifier?} accepts symbols too. The four-argument comparison
;;> from syntactic closures is exported as \code{sc-identifier=?}.
(define-library (srfi 211)
  (export syntax unwrap-syntax identifier? free-identifier=? bound-identifier=?
          identifier->symbol generate-identifier construct-identifier
          preidentifier? presyntax->datum preidentifier->symbol unwrap-presyntax
          er-macro-transformer ir-macro-transformer
          syntax-case syntax->datum datum->syntax generate-temporaries
          with-syntax quasisyntax unsyntax unsyntax-splicing syntax-violation
          identifier-syntax make-variable-transformer with-ellipsis
          define-syntax-parameter syntax-parameterize define-macro lisp-transformer
          sc-macro-transformer rsc-macro-transformer make-syntactic-closure
          close-syntax capture-syntactic-environment sc-identifier=?
          make-synthetic-identifier)
  (import (srfi 211 low-level)
          (srfi 211 presyntax)
          (only (srfi 211 explicit-renaming) er-macro-transformer)
          (srfi 211 implicit-renaming)
          (srfi 211 syntax-case)
          (srfi 211 identifier-syntax)
          (srfi 211 variable-transformer)
          (srfi 211 with-ellipsis)
          (srfi 211 syntax-parameter)
          (srfi 211 define-macro)
          (rename (except (srfi 211 syntactic-closures) identifier?)
                  (identifier=? sc-identifier=?))))
