;;> SRFI 159 combinator formatting, using the shared SRFI 166 engine with
;;> symbol-named state macros, legacy precision and SI-prefix defaults.
(define-library (srfi 159)
  (export show displayed written written-simply escaped maybe-escaped numeric numeric/comma numeric/si numeric/fitted nl fl space-to tab-to nothing each each-in-list joined joined/prefix joined/suffix joined/last joined/dot joined/range padded padded/right padded/both trimmed trimmed/right trimmed/both trimmed/lazy fitted fitted/right fitted/both output-default fn with with! forked call-with-output pretty pretty-simply columnar tabular wrapped wrapped/list wrapped/char justified from-file line-numbers as-unicode unicode-terminal-width as-red as-blue as-green as-cyan as-yellow as-magenta as-white as-black as-bold as-underline)
  (import (srfi 159 base) (srfi 159 columnar) (srfi 159 unicode) (srfi 159 color)))
