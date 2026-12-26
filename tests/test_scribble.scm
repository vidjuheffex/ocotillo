(import (scheme base) (srfi 64) (only (srfi 152) string-contains)
        (chibi scribble) (ocotillo scribble) (only (sxml sxpath) sxpath))

(test-begin "shared documentation")
(test-equal '(bold "x") (scribble-read (open-input-string "(bold \"x\")")))
(test-equal '((code "a")) (scribble-parse (open-input-string "\\code{a}")))
(test-equal '(*TOP* "Use " (strong (em "this")) " " (code "x"))
            (scribble->sxml "Use \\bold{\\italic{this}} \\var{x}"))
(test-equal "<code>a&lt;b &amp; c</code>"
            (documentation->html (scribble->sxml "\\code{a<b & c}")))
(test-equal "<em>x</em>" (documentation->xml (scribble->sxml "\\emph{x}")))
(test-equal "<a href=\"https://example.org/?a=1&amp;b=2\">go</a>"
            (documentation->markdown
              (scribble->sxml "\\hyperlink[\"https://example.org/?a=1&b=2\"]{go}")))
(test-equal "\\*\\[x\\]&lt;a&gt;" (documentation->markdown (scribble->sxml "*[x]<a>")))
(test-assert "longer fence" (string-contains
  (documentation->markdown (scribble->sxml "\\codeblock{~~~}")) "~~~~scheme\n~~~\n~~~~"))
(test-equal "examples are data" '(*TOP* (pre (code "(error 42)\n")))
            (scribble->sxml "\\example[(error 42)]"))
(test-error #t (scribble->sxml "\\hyperlink[\"javascript:alert(1)\"]{x}"))
(test-error #t (scribble->sxml "\\eval{(exit)}"))
(test-error #t (scribble->sxml "\\ref{absent}"))
(test-equal "adjacency, indentation, case and dotted arguments"
            '((procedure f 3 "A\nB" (x . rest)) (value y 6 ""))
            (documentation-source
              ";;> A\n  ;;> B\n(define (F X . REST) x)\n;;> ignored\n\n(define y 3)" #t))
(test-equal "declaration and signatures"
            '((library (lib) 2 "Lib") (export f f) (export m macro)
              (procedure f 3 "" () (arg)) (syntax m 4 "" (_ a ...)))
            (documentation-source
              ";;> Lib\n(define-library (lib) (export f (rename m macro)) (begin
(define f (case-lambda (() 1) ((arg) arg)))
(define-syntax m (syntax-rules () ((_ a ...) 1)))))"))
(let* ((rows (documentation-source
               "(define-library (sample) (export (rename g f)) (begin
;;> Use \\ref{f}.
(define g (lambda (x) x))
(define hidden 42)))"))
       (tree (documentation-reference (list rows)))
       (md (documentation->markdown tree)))
  (test-equal '((code "(f x)")) ((sxpath '(article section section pre code)) tree))
  (test-assert (string-contains md "{#binding-66}"))
  (test-assert (string-contains md "href=\"#binding-66\""))
  (test-assert (not (string-contains md "hidden"))))
(let* ((facade '((library (facade) 1 "")
                 (export p:get lookup "(records)" (procedure get 7 "Read a field." (record)))))
       (tree (documentation-reference (list facade))))
  (test-equal "use the public name for an analyzed re-export"
              '((code "(lookup record)")) ((sxpath '(article section section pre code)) tree))
  (test-assert (string-contains (documentation->html tree) "Read a field."))
  (let* ((source '((library (records) 1 "") (export get get)
                   (procedure get 7 "See \\ref{get}." (obj))))
         (page (documentation->html (documentation-reference (list source facade)))))
    (test-assert "prefer written formals" (string-contains page "(lookup obj)"))
    (test-assert "keep the declaring library's reference"
                 (string-contains page "href=\"#library-287265636f72647329-binding-676574\""))
    (test-assert (not (string-contains page "Read a field.")))))
(test-end "shared documentation")
