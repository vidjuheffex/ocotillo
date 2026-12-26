(define (written datum)
  (let ((port (open-output-string)))
    (write datum port)
    (get-output-string port)))

(define (literal args block?)
  (string-concatenate
    (map (lambda (arg)
           (if (string? arg) arg
               (string-append (written arg) (if block? "\n" ""))))
         args)))

(define (http-link url body)
  (let ((uri (string->uri url)))
    (unless (and (uri-scheme uri)
                 (member (string-downcase (uri-scheme uri)) '("http" "https"))
                 (uri-host uri) (not (equal? "" (uri-host uri))))
      (error "Scribble hyperlinks require an HTTP(S) URL" url))
    `(a (@ (href ,url)) ,@body)))

;;> Convert a markup string into an SXML fragment rooted at \code{*TOP*}.
;;> An optional resolver takes a library name string or false and an
;;> identifier string, and returns a trusted link target or false.
(define (scribble->sxml markup . resolver)
  (define (convert node)
    (cond
      ((string? node) node)
      ((not (pair? node)) (error "Expected a Scribble command" node))
      (else
       (let ((args (cdr node)))
         (case (car node)
           ((var code) `(code ,(literal args #f)))
           ((bold) `(strong ,@(map convert args)))
           ((italic emph) `(em ,@(map convert args)))
           ((example codeblock) `(pre (code ,(literal args #t))))
           ((hyperlink)
            (unless (and (pair? args) (string? (car args)) (pair? (cdr args)))
              (error "Expected a URL and link text" node))
            (http-link (car args) (map convert (cdr args))))
           ((ref)
            (unless (and (or (= (length args) 1) (= (length args) 2))
                         (every string? args))
              (error "Expected a binding reference" node))
            (let* ((qualified? (pair? (cdr args)))
                   (lib (and qualified? (car args)))
                   (name (if qualified? (cadr args) (car args)))
                   (href (and (pair? resolver) ((car resolver) lib name))))
              (unless href (error "Unresolved documentation reference" node))
              `(a (@ (href ,href)) (code ,name))))
           (else (error "Unsupported Scribble command" (car node))))))))
  (cons '*TOP* (map convert (scribble-parse (open-input-string markup)))))

;;> Serialize a documentation tree or fragment with SRL's HTML method.
(define (documentation->html tree)
  (srl:sxml->html-noindent tree))

;;> Serialize SXML with SRL's XML method. Use a single document element
;;> for a standalone XML document.
(define (documentation->xml tree)
  (srl:sxml->xml-noindent tree))

(define markdown-special (string->list "\\*_{}[]()#!|~`"))

(define (markdown-text text)
  (let ((out (open-output-string)))
    (string-for-each
      (lambda (c)
        (when (memv c markdown-special)
          (write-char #\\ out))
        (write-char c out))
      (srl:string->char-data text))
    (get-output-string out)))

(define (fenced text)
  ;; A fence longer than every run in the example cannot close early.
  (let loop ((chars (string->list text)) (run 0) (size 3))
    (if (null? chars)
        (let ((fence (make-string size #\~)))
          (string-append "\n\n" fence "scheme\n" text
                         (if (string-suffix? "\n" text) "" "\n") fence "\n\n"))
        (let ((next (if (char=? (car chars) #\~) (+ run 1) 0)))
          (loop (cdr chars) next (max size (+ next 1)))))))

;;> Render documentation SXML as MkDocs Markdown. Keep inline HTML for
;;> Scheme identifiers and links. Headings use the attr_list extension.
(define (documentation->markdown tree)
  (define (render node)
    (define (body) (string-concatenate (map render (cdr node))))
    (cond
      ((string? node) (markdown-text node))
      (else
       (case (car node)
         ((*TOP* article section) (body))
         ((@ @@) "")
         ((h1 h2 h3)
          (let* ((attributes (assq '@ (filter pair? (cdr node))))
                 (id (and attributes (assq 'id (cdr attributes)))))
            (string-append (case (car node) ((h1) "# ") ((h2) "## ") (else "### "))
                           (body) (if id (string-append " {#" (cadr id) "}") "")
                           "\n\n")))
         ((p) (string-append (body) "\n\n"))
         ((pre) (fenced (cadadr node)))
         ((code strong em a) (documentation->html node))
         (else (error "Unsupported Markdown element" (car node)))))))
  (render tree))
