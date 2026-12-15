;;> The matcher shares the expander's hygienic pattern and template machinery.
;;> SRFI 211 permits the underscore and ellipsis as explicit literals.
(define-library (srfi 211 syntax-case)
  (export syntax-case syntax identifier? bound-identifier=? free-identifier=?
          syntax->datum datum->syntax generate-temporaries with-syntax
          quasisyntax unsyntax unsyntax-splicing syntax-violation)
  (import (scheme base)
          (only (srfi 211 low-level) syntax identifier? bound-identifier=? free-identifier=?)
          (only ocotillo.lang.core syntax-case quasisyntax unsyntax unsyntax-splicing)
          (rename (only ocotillo.lang.expand syntax-to-datum datum-to-syntax
                        generate-temporaries syntax-violation)
                  (syntax-to-datum syntax->datum)
                  (datum-to-syntax datum->syntax)))
  (begin
    (define-syntax with-syntax
      (syntax-rules ()
        ((_ ((pattern expr) ...) body1 body ...)
         (syntax-case (list expr ...) ()
           ((pattern ...) (let () body1 body ...))))))))
