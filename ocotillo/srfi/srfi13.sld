;;> Initial SRFI 13 compatibility layer; additional procedures pending.
(define-library (srfi 13)
  (export string-every
          string-any
          string-index
          string-index-right
          string-skip
          string-skip-right
          string-count
          string-filter
          string-delete
          string-trim
          string-trim-right
          string-trim-both
          string-null?
          string-tabulate
          string-unfold
          string-unfold-right
          string-take
          string-drop
          string-take-right
          string-drop-right
          string-pad
          string-pad-right
          string-replace
          string-prefix-length
          string-suffix-length
          string-prefix?
          string-suffix?
          string-contains
          string-contains-right
          string-concatenate
          string-concatenate-reverse
          string-join
          string-fold
          string-fold-right
          reverse-list->string)
  (import (only (scheme base) define)
          ocotillo.lang.dot_syntax
          (only (srfi 152)
          string-null?
          string-tabulate
          string-unfold
          string-unfold-right
          string-take
          string-drop
          string-take-right
          string-drop-right
          string-pad
          string-pad-right
          string-replace
          string-prefix-length
          string-suffix-length
          string-prefix?
          string-suffix?
          string-contains
          string-contains-right
          string-concatenate
          string-concatenate-reverse
          string-join
          string-fold
          string-fold-right
          reverse-list->string))
  (begin
    (define string-every ocotillo.runtime.srfi13_runtime..string_every)
    (define string-any ocotillo.runtime.srfi13_runtime..string_any)
    (define string-index ocotillo.runtime.srfi13_runtime..string_index)
    (define string-index-right ocotillo.runtime.srfi13_runtime..string_index_right)
    (define string-skip ocotillo.runtime.srfi13_runtime..string_skip)
    (define string-skip-right ocotillo.runtime.srfi13_runtime..string_skip_right)
    (define string-count ocotillo.runtime.srfi13_runtime..string_count)
    (define string-filter ocotillo.runtime.srfi13_runtime..string_filter)
    (define string-delete ocotillo.runtime.srfi13_runtime..string_delete)
    (define string-trim ocotillo.runtime.srfi13_runtime..string_trim)
    (define string-trim-right ocotillo.runtime.srfi13_runtime..string_trim_right)
    (define string-trim-both ocotillo.runtime.srfi13_runtime..string_trim_both)))
