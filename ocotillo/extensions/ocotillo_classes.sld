;;> SOOP-style single inheritance with first-class class values.
(define-library (ocotillo classes)
  (export define-class <root> class? object-class class-name is-a? subclass?)
  (import (scheme base) (srfi 211 syntax-case)
          (prefix ocotillo.runtime.classes rt-))
  (begin
    ;;> The common ancestor of Scheme classes. It takes no arguments.
    (define <root> rt-root)
    ;;> Recognize Scheme class descriptors and native Python classes.
    (define class? rt-class-q)
    ;;> Return the most specific class of an instance.
    (define object-class rt-object-class)
    ;;> Return the class name as a string.
    (define class-name rt-class-name)
    ;;> Test membership, including instances of subclasses.
    (define is-a? rt-is-a-q)
    ;;> Test whether the first class is the second or derives from it.
    (define subclass? rt-subclass-q)

    ;;> Define a class, its constructor, predicate and public field procedures.
    (define-syntax define-class
      (lambda (form)
        (define (reject message part)
          (syntax-violation 'define-class message form part))

        (define (check-names ids)
          (let loop ((rest ids) (seen '()))
            (unless (null? rest)
              (let ((id (car rest)))
                (unless (identifier? id) (reject "expected an identifier" id))
                (when (memq (syntax->datum id) seen)
                  (reject "duplicate name in class definition" id))
                (loop (cdr rest) (cons (syntax->datum id) seen))))))

        (define (parse-clauses clauses)
          (let loop ((rest clauses) (seen '()))
            (if (null? rest)
                seen
                (let* ((clause (car rest))
                       (key (and (pair? clause) (syntax->datum (car clause))))
                       (args (and (list? clause) (cdr clause))))
                  (when (assq key seen) (reject "duplicate class clause" clause))
                  (unless (and args
                               (case key
                                 ((ivars) #t)
                                 ((constructor predicate)
                                  (and (= 1 (length args)) (identifier? (car args))))
                                 ((prefix) (and (= 1 (length args)) (string? (car args))))
                                 (else #f)))
                    (reject "invalid or unsupported class clause" clause))
                  (loop (cdr rest) (cons (cons key args) seen))))))

        ;; SOOP defaults to private, mutable fields. Either modifier may
        ;; appear first, but visibility and mutability each occur at most once.
        (define (parse-field spec)
          (unless (and (list? spec) (>= (length spec) 2))
            (reject "expected an instance variable and initializer" spec))
          (let loop ((rest spec) (visibility #f) (mutability #f))
            (if (null? (cddr rest))
                (begin
                  (unless (identifier? (car rest)) (reject "expected a field name" spec))
                  (list (car rest) (cadr rest) (eq? visibility 'public)
                        (not (eq? mutability 'immutable))))
                (let ((modifier (syntax->datum (car rest))))
                  (case modifier
                    ((public private)
                     (when visibility (reject "duplicate visibility" spec))
                     (loop (cdr rest) modifier mutability))
                    ((mutable immutable)
                     (when mutability (reject "duplicate mutability" spec))
                     (loop (cdr rest) visibility modifier))
                    (else (reject "unknown field modifier" spec)))))))

        (syntax-case form ()
          ((_ (name arg ...) (base actual ...) clause ...)
           (and (identifier? #'name) (identifier? #'base))
           (let* ((options (parse-clauses #'(clause ...)))
                  (spelling (symbol->string (syntax->datum #'name)))
                  (fields (map parse-field (cond ((assq 'ivars options) => cdr)
                                                 (else '())))))
             (define (option key default)
               (cond ((assq key options) => cadr) (else default)))
             (define (generated text)
               (datum->syntax #'name (string->symbol text)))
             (define (accessors field index)
               (if (not (list-ref field 2))
                   '()
                   (let ((stem (string-append (option 'prefix (string-append spelling "-"))
                                              (symbol->string (syntax->datum (car field))))))
                     (with-syntax ((getter (generated stem))
                                   (setter (generated (string-append stem "-set!")))
                                   (offset index))
                       (cons #'(define (getter obj)
                                 (vector-ref (rt-class-fields name obj) offset))
                             (if (list-ref field 3)
                                 (list #'(define (setter obj value)
                                           (vector-set! (rt-class-fields name obj) offset value)))
                                 '()))))))
             (define (field-definitions rest index)
               (if (null? rest)
                   '()
                   (append (accessors (car rest) index)
                           (field-definitions (cdr rest) (+ index 1)))))
             (check-names #'(arg ...))
             (check-names (map car fields))
             (with-syntax
               ((maker (option 'constructor (generated (string-append "make-" spelling))))
                (pred (option 'predicate (generated (string-append spelling "?"))))
                ((param ...) (generate-temporaries #'(arg ...)))
                ((field ...) (map car fields))
                ((initial ...) (map cadr fields))
                ((definition ...) (field-definitions fields 0)))
               ;; Check all generated bindings together. A custom constructor
               ;; or field prefix must never replace the class itself.
               (check-names (append #'(name maker pred)
                                    (map (lambda (def) (car (cadr def))) #'(definition ...))))
               #'(begin
                   (define name
                     (rt-new-class 'name base
                       (lambda (parent arg ...)
                         (parent actual ...)
                         (let* ((field initial) ...) (vector field ...)))))
                   (define (maker param ...) (rt-construct name param ...))
                   (define (pred obj) (is-a? obj name))
                   definition ...))))
          (_ (syntax-violation 'define-class "invalid class definition" form)))))))
