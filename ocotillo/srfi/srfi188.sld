;;> Splicing syntax bindings are provided by the expander, since a portable
;;> R7RS macro cannot splice a local syntax scope into a definition context.
(define-library (srfi 188)
  (export splicing-let-syntax splicing-letrec-syntax)
  (import (only ocotillo.lang.core splicing-let-syntax splicing-letrec-syntax)))
