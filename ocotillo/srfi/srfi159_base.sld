;;> The withdrawn SRFI 159 uses symbol-named state variables, not the
;;> hygienic first-class variables of SRFI 166. The compatibility macros
;;> translate symbols through the same shared state core.
(define-library (srfi 159 base)
  (export show displayed written written-simply escaped maybe-escaped numeric numeric/comma numeric/si numeric/fitted nl fl space-to tab-to nothing each each-in-list joined joined/prefix joined/suffix joined/last joined/dot joined/range padded padded/right padded/both trimmed trimmed/right trimmed/both trimmed/lazy fitted fitted/right fitted/both output-default fn with with! forked call-with-output pretty pretty-simply)
  (import (scheme base)
          (only (srfi 166 base) displayed written written-simply escaped maybe-escaped numeric numeric/fitted nl fl space-to tab-to nothing each each-in-list joined joined/prefix joined/suffix joined/last joined/dot joined/range padded padded/right padded/both trimmed trimmed/right trimmed/both trimmed/lazy fitted fitted/right fitted/both output-default forked call-with-output)
          (only (srfi 166 pretty) pretty pretty-simply)
          (prefix (ocotillo show core) modern:))
  (begin
    (define legacy-state
      (modern:legacy_resolver
       '(port row col width output writer pad-char ellipsis string-width substring/width substring/preserve radix precision decimal-sep decimal-align sign-rule comma-sep comma-rule word-separator? ambiguous-is-wide? pretty-environment legacy?)
       (list modern:port modern:row modern:col modern:width modern:output modern:writer modern:pad-char modern:ellipsis modern:string-width modern:substring/width modern:substring/preserve modern:radix modern:precision modern:decimal-sep modern:decimal-align modern:sign-rule modern:comma-sep modern:comma-rule modern:word-separator? modern:ambiguous-is-wide? modern:pretty-environment modern:legacy?)))
    (define-syntax fn
      (syntax-rules ()
        ((_ (clause ...) body ...)
         (legacy-fn (clause ...) () body ...))))
    (define-syntax legacy-fn
      (syntax-rules ()
        ((_ () (binding ...) body ...)
         (modern:fn (binding ...) body ...))
        ((_ ((id key) rest ...) (bindings ...) body ...)
         (legacy-fn (rest ...) (bindings ... (id (legacy-state 'key))) body ...))
        ((_ ((id) rest ...) (bindings ...) body ...)
         (legacy-fn (rest ...) (bindings ... (id (legacy-state 'id))) body ...))
        ((_ (id rest ...) (bindings ...) body ...)
         (legacy-fn (rest ...) (bindings ... (id (legacy-state 'id))) body ...))))
    (define-syntax with
      (syntax-rules ()
        ((_ ((key val) ...) fmt ...)
         (modern:with (((legacy-state 'key) val) ...) fmt ...))))
    (define-syntax with!
      (syntax-rules ()
        ((_ (key val) ...)
         (modern:with! ((legacy-state 'key) val) ...))))
    (define (show dest . args)
      (modern:show dest
        (modern:with ((modern:legacy? #t)) (each-in-list args))))
    ;; SRFI 159 numeric/comma's optional arguments start with radix.
    (define (numeric/comma n . args)
      (modern:with ((modern:comma-rule 3)) (apply modern:numeric n args)))
    (define (numeric/si n . args)
      (if (null? args) (modern:numeric/si n 1024)
          (apply modern:numeric/si n args)))))
