(import (scheme base)
        (scheme char)
        (srfi 14)
        (prefix (srfi 13) s:)
        (srfi 64))

(test-begin "srfi-13")
(test-assert (cond-expand (srfi-13 #t) (else #f)))
(test-assert (cond-expand ((library (srfi 13)) #t) (else #f)))
(test-group "character criteria"
  (test-equal 2 (s:string-index "aab" #\b))
  (test-equal 0 (s:string-index "abc" char-set:letter))
  (test-equal #f (s:string-index "abc" #\z))
  (test-equal 2 (s:string-index-right "aba" #\a))
  (test-equal 2 (s:string-skip "aab" #\a))
  (test-equal 1 (s:string-skip-right "aba" #\a))
  (test-equal 2 (s:string-count "aba" #\a))
  (test-equal "aa" (s:string-filter #\a "aba"))
  (test-equal "b" (s:string-delete #\a "aba"))
  (test-equal "abc" (s:string-trim-both " abc "))
  (test-equal "b" (s:string-trim-both "aabaa" #\a))
  (test-assert (s:string-every char-set:letter "abc"))
  (test-assert (s:string-any #\b "abc"))
  (test-equal '("ab" "cd") (s:string-tokenize " ab cd ")))
(test-group "bounded operations"
  (test-equal "BC" (s:string-map char-upcase "abcd" 1 3))
  (test-equal "cb" (s:string-reverse "abcd" 1 3))
  (test-equal 1 (s:string-contains-ci "xAbC" "ab"))
  (test-equal 2 (s:string-prefix-length-ci "ABx" "abY"))
  (test-equal 2 (s:string-suffix-length-ci "xAB" "Yab"))
  (test-assert (s:string-prefix-ci? "AB" "abc"))
  (test-assert (s:string-suffix-ci? "BC" "abc"))
  (test-equal #t (s:string= "xab" "ab" 1 3))
  (test-equal #t (s:string< "ab" "ac"))
  (test-equal #f (s:string> "ab" "ac"))
  (test-equal #t (s:string= "" ""))
  (test-equal #t (s:string-ci= "ABC" "abc"))
  (test-equal 1 (s:string-compare "ab" "ac"
                  (lambda (i) i) (lambda (i) #f) (lambda (i) #f)))
  (test-equal (s:string-hash-ci "ABC" 101)
              (s:string-hash-ci "abc" 101))
  (test-assert (< (s:string-hash "abc" 7) 7)))
(test-group "mutation and sharing"
  (let ((s (string-copy "abcd")))
    (s:string-reverse! s 1 3)
    (test-equal "acbd" s)
    (s:string-upcase! s 1 3)
    (test-equal "aCBd" s)
    (s:string-map! char-downcase s 1 3)
    (test-equal "acbd" s))
  (test-equal "bc" (s:substring/shared "abcd" 1 3))
  (test-equal "abc" (s:string-append/shared "a" "bc"))
  (test-equal "cabcab" (s:xsubstring "abc" -1 5))
  (let ((s (string-copy "......")))
    (s:string-xcopy! s 1 "ab" 0 4)
    (test-equal ".abab." s)))
(test-group "validation"
  (test-assert (s:substring-spec-ok? "abc" 0 3))
  (test-equal #f (s:substring-spec-ok? "abc" 0 4))
  (test-equal #f (s:substring-spec-ok? "abc" 2 1)))
(test-group "optional arguments"
  (test-equal '(1 2)
    (s:let-string-start+end (start end) 'test "abc" '(1 2)
      (list start end)))
  (test-equal '(0 3)
    (call-with-values
      (lambda () (s:string-parse-final-start+end 'test "abc" '()))
      list))
  (test-equal '(1 3)
    (call-with-values
      (lambda () (s:string-parse-final-start+end 'test "abc" '(1)))
      list))
  (test-equal '((extra) 1 2)
    (call-with-values
      (lambda () (s:string-parse-start+end 'test "abc" '(1 2 extra)))
      list))
  (test-error (s:string-parse-final-start+end 'test "abc" '(0 2 extra)))
  (test-error (s:check-substring-spec 'test "abc" 0 4)))
(test-group "KMP"
  (let ((rv (s:make-kmp-restart-vector "abc")))
    (test-equal '#(-1 0 0) rv)
    (test-equal 1 (s:kmp-step "abc" rv #\a 0 char=? 0))
    (test-equal 0 (s:kmp-step "abc" rv #\x 1 char=? 0))
    (test-equal 2 (s:string-kmp-partial-search "abc" rv "xxab" 0))
    (test-equal -1 (s:string-kmp-partial-search "abc" rv "c" 2))))
(test-group "Unicode and bounds"
  (test-equal 1 (s:string-index "😀λx" #\λ))
  (test-equal "Λ" (s:string-upcase "aλb" 1 2))
  (test-equal "😀λ" (s:string-reverse "λ😀"))
  (test-equal 1 (s:string-contains-ci "😀Λ" "λ"))
  (test-equal "" (s:string-filter #\x "abc"))
  (test-equal #f (s:string-index "" #\a))
  (test-error (s:string-index "abc" #\a -1))
  (test-error (s:string-map char-upcase "abc" 0 4))
  (test-error (s:string-index "abc" 42)))
(test-group "callback results"
  (test-equal 'last (s:string-every (lambda (c) 'last) "ab"))
  (test-equal 'found (s:string-any (lambda (c) 'found) "ab"))
  (test-equal '(equal 2)
    (s:string-compare-ci "AB" "ab"
      (lambda (i) (list 'less i))
      (lambda (i) (list 'equal i))
      (lambda (i) (list 'greater i))))
  (test-equal 42
    (call/cc
      (lambda (exit)
        (s:string-every (lambda (c) (exit 42)) "a")))))
(test-group "Unicode simple case mappings"
  (test-equal "i" (s:string-downcase "İ"))
  (test-equal "ß" (s:string-upcase "ß"))
  (test-equal "ᾈ" (s:string-upcase "ᾀ"))
  (test-equal "ǅ" (s:string-titlecase "ǆ"))
  (test-equal "中A" (s:string-titlecase "中a"))
  (test-equal #t (s:string-ci= "İ" "i"))
  (let ((s (string-copy "İß")))
    (s:string-downcase! s)
    (test-equal "iß" s)))
(test-group "callback tail recursion"
  (test-equal 'done
    (let loop ((n 5000))
      (if (= n 0) 'done
          (s:string-every (lambda (c) (loop (- n 1))) "a"))))
  (test-equal 'done
    (let loop ((n 5000))
      (if (= n 0) 'done
          (s:string-any (lambda (c) (loop (- n 1))) "a"))))
  (test-equal 'done
    (let loop ((n 5000))
      (if (= n 0) 'done
          (s:string-compare "a" "a"
            (lambda (i) #f)
            (lambda (i) (loop (- n 1)))
            (lambda (i) #f)))))
  (test-equal 'done
    (let loop ((n 5000))
      (if (= n 0) 'done
          (s:string-compare-ci "A" "a"
            (lambda (i) #f)
            (lambda (i) (loop (- n 1)))
            (lambda (i) #f))))))
(test-end "srfi-13")
