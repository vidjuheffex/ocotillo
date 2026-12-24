;;> Extended string operations with bounded searches, character-set criteria,
;;> destructive updates and optional shared storage.
(define-library (srfi 13)
  (export make-kmp-restart-vector kmp-step string-kmp-partial-search
          string-parse-start+end string-parse-final-start+end let-string-start+end check-substring-spec substring-spec-ok?
          string? make-string string string-length string-ref string-set! string-append list->string string-fill! string->list string-copy string-copy!
          string-tokenize
          string-upcase string-downcase string-titlecase string-upcase! string-downcase! string-titlecase!
          string-map string-for-each string-for-each-index string-map! string-reverse string-reverse! substring/shared xsubstring string-xcopy! string-append/shared string-concatenate/shared string-concatenate-reverse/shared
          string-prefix-length-ci string-suffix-length-ci string-prefix-ci? string-suffix-ci? string-contains-ci string-hash string-hash-ci
          string-compare string-compare-ci string= string<> string< string> string<= string>= string-ci= string-ci<> string-ci< string-ci> string-ci<= string-ci>=
          string-every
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
          string-concatenate
          string-concatenate-reverse
          string-join
          string-fold
          string-fold-right
          reverse-list->string)
  (import (only (scheme base) else ... quote + = < cond let apply define define-syntax syntax-rules lambda let* if null? car cdr and <= exact-integer? unless error values call-with-values string? make-string string string-length string-ref string-set! string-append list->string string-fill! string->list string-copy string-copy!)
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
          string-concatenate
          string-concatenate-reverse
          string-join
          string-fold
          string-fold-right
          reverse-list->string))
  (begin
    (define normalize-criterion ocotillo.runtime.srfi13_runtime..criterion)
    (define (string-every criterion s . args)
      (call-with-values
        (lambda () (string-parse-final-start+end 'string-every s args))
        (lambda (start end)
          (let ((pred (normalize-criterion criterion)))
            (let loop ((i start))
              (cond ((= i end) #t)
                    ((= (+ i 1) end) (pred (string-ref s i)))
                    ((pred (string-ref s i)) (loop (+ i 1)))
                    (else #f)))))))
    (define (string-any criterion s . args)
      (call-with-values
        (lambda () (string-parse-final-start+end 'string-any s args))
        (lambda (start end)
          (let ((pred (normalize-criterion criterion)))
            (let loop ((i start))
              (cond ((= i end) #f)
                    ((= (+ i 1) end) (pred (string-ref s i)))
                    (else (let ((result (pred (string-ref s i))))
                            (if result result (loop (+ i 1)))))))))))
    (define string-index ocotillo.runtime.srfi13_runtime..string_index)
    (define string-index-right ocotillo.runtime.srfi13_runtime..string_index_right)
    (define string-skip ocotillo.runtime.srfi13_runtime..string_skip)
    (define string-skip-right ocotillo.runtime.srfi13_runtime..string_skip_right)
    (define string-count ocotillo.runtime.srfi13_runtime..string_count)
    (define string-filter ocotillo.runtime.srfi13_runtime..string_filter)
    (define string-delete ocotillo.runtime.srfi13_runtime..string_delete)
    (define string-trim ocotillo.runtime.srfi13_runtime..string_trim)
    (define string-trim-right ocotillo.runtime.srfi13_runtime..string_trim_right)
    (define string-trim-both ocotillo.runtime.srfi13_runtime..string_trim_both)
    (define comparison-result ocotillo.runtime.srfi13_runtime..comparison_result)
    (define comparison-result-ci ocotillo.runtime.srfi13_runtime..comparison_result_ci)
    (define (string-compare s1 s2 less equal greater . bounds)
      (call-with-values
        (lambda () (apply comparison-result s1 s2 bounds))
        (lambda (order index)
          (cond ((< order 0) (less index))
                ((= order 0) (equal index))
                (else (greater index))))))
    (define (string-compare-ci s1 s2 less equal greater . bounds)
      (call-with-values
        (lambda () (apply comparison-result-ci s1 s2 bounds))
        (lambda (order index)
          (cond ((< order 0) (less index))
                ((= order 0) (equal index))
                (else (greater index))))))
    (define string= ocotillo.runtime.srfi13_runtime..string_eq)
    (define string<> ocotillo.runtime.srfi13_runtime..string_ne)
    (define string< ocotillo.runtime.srfi13_runtime..string_lt)
    (define string> ocotillo.runtime.srfi13_runtime..string_gt)
    (define string<= ocotillo.runtime.srfi13_runtime..string_le)
    (define string>= ocotillo.runtime.srfi13_runtime..string_ge)
    (define string-ci= ocotillo.runtime.srfi13_runtime..string_ci_eq)
    (define string-ci<> ocotillo.runtime.srfi13_runtime..string_ci_ne)
    (define string-ci< ocotillo.runtime.srfi13_runtime..string_ci_lt)
    (define string-ci> ocotillo.runtime.srfi13_runtime..string_ci_gt)
    (define string-ci<= ocotillo.runtime.srfi13_runtime..string_ci_le)
    (define string-ci>= ocotillo.runtime.srfi13_runtime..string_ci_ge)
    (define string-prefix-length-ci ocotillo.runtime.srfi13_runtime..string_prefix_length_ci)
    (define string-suffix-length-ci ocotillo.runtime.srfi13_runtime..string_suffix_length_ci)
    (define string-prefix-ci? ocotillo.runtime.srfi13_runtime..string_prefix_ci_q)
    (define string-suffix-ci? ocotillo.runtime.srfi13_runtime..string_suffix_ci_q)
    (define string-contains-ci ocotillo.runtime.srfi13_runtime..string_contains_ci)
    (define string-hash ocotillo.runtime.srfi13_runtime..string_hash)
    (define string-hash-ci ocotillo.runtime.srfi13_runtime..string_hash_ci)
    (define string-map ocotillo.runtime.srfi13_runtime..string_map)
    (define string-for-each ocotillo.runtime.srfi13_runtime..string_for_each)
    (define string-for-each-index ocotillo.runtime.srfi13_runtime..string_for_each_index)
    (define string-map! ocotillo.runtime.srfi13_runtime..string_map_bang)
    (define string-reverse ocotillo.runtime.srfi13_runtime..string_reverse)
    (define string-reverse! ocotillo.runtime.srfi13_runtime..string_reverse_bang)
    (define substring/shared ocotillo.runtime.srfi13_runtime..substring_shared)
    (define xsubstring ocotillo.runtime.srfi13_runtime..xsubstring)
    (define string-xcopy! ocotillo.runtime.srfi13_runtime..string_xcopy_bang)
    (define string-append/shared ocotillo.runtime.srfi13_runtime..string_append_shared)
    (define string-concatenate/shared ocotillo.runtime.srfi13_runtime..string_concatenate_shared)
    (define string-concatenate-reverse/shared ocotillo.runtime.srfi13_runtime..string_concatenate_reverse_shared)
    (define string-upcase ocotillo.runtime.srfi13_runtime..string_upcase)
    (define string-downcase ocotillo.runtime.srfi13_runtime..string_downcase)
    (define string-titlecase ocotillo.runtime.srfi13_runtime..string_titlecase)
    (define string-upcase! ocotillo.runtime.srfi13_runtime..string_upcase_bang)
    (define string-downcase! ocotillo.runtime.srfi13_runtime..string_downcase_bang)
    (define string-titlecase! ocotillo.runtime.srfi13_runtime..string_titlecase_bang)
    (define string-tokenize ocotillo.runtime.srfi13_runtime..string_tokenize)
    (define (substring-spec-ok? s start end)
      (and (string? s) (exact-integer? start) (exact-integer? end)
           (<= 0 start end (string-length s))))
    (define (check-substring-spec proc s start end)
      (unless (substring-spec-ok? s start end)
        (error "invalid substring specification" proc s start end)))
    (define (string-parse-start+end proc s args)
      (let* ((len (string-length s))
             (start (if (null? args) 0 (car args)))
             (tail (if (null? args) args (cdr args)))
             (end (if (null? tail) len (car tail)))
             (rest (if (null? tail) tail (cdr tail))))
        (check-substring-spec proc s start end)
        (values rest start end)))
    (define (string-parse-final-start+end proc s args)
      (call-with-values
        (lambda () (string-parse-start+end proc s args))
        (lambda (rest start end)
          (unless (null? rest) (error "extra arguments" proc rest))
          (values start end))))
    (define-syntax let-string-start+end
      (syntax-rules ()
        ((_ (start end rest) proc s args body ...)
         (call-with-values
           (lambda () (string-parse-start+end proc s args))
           (lambda (rest start end) body ...)))
        ((_ (start end) proc s args body ...)
         (call-with-values
           (lambda () (string-parse-final-start+end proc s args))
           (lambda (start end) body ...)))))
  
    (define make-kmp-restart-vector ocotillo.runtime.srfi13_runtime..make_kmp_restart_vector)
    (define kmp-step ocotillo.runtime.srfi13_runtime..kmp_step)
    (define string-kmp-partial-search ocotillo.runtime.srfi13_runtime..string_kmp_partial_search)))
