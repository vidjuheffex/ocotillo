;; R7RS-large Tangerine adopted the SRFI 159 interface, not SRFI 166.
(define-library (scheme show)
  (export show displayed written written-simply escaped maybe-escaped numeric numeric/comma numeric/si numeric/fitted nl fl space-to tab-to nothing each each-in-list joined joined/prefix joined/suffix joined/last joined/dot joined/range padded padded/right padded/both trimmed trimmed/right trimmed/both trimmed/lazy fitted fitted/right fitted/both output-default fn with with! forked call-with-output pretty pretty-simply columnar tabular wrapped wrapped/list wrapped/char justified from-file line-numbers as-unicode unicode-terminal-width as-red as-blue as-green as-cyan as-yellow as-magenta as-white as-black as-bold as-underline)
  (import (srfi 159)))
