;;> Draft #2 (November 29, 2026). Conditions combine independent facts about
;;> an exception. Accessors use the first matching component in argument order.
;;> Native Scheme errors and Python exceptions retain their identity.
;;>
;;> \codeblock{
;;> (import (scheme base) (srfi 288))
;;> (define-condition-type &line (make-line n) line? (n line-number))
;;> (define problem (condition (make-line 7) (make-message-condition "Bad input")))
;;> (line-number problem) ; => 7
;;> (condition-message problem) ; => "Bad input"
;;> }
(define-library (srfi 288)
  (export define-condition-type condition? condition
          make-warning warning?
          make-message-condition message-condition? condition-message
          make-irritants-condition irritants-condition? condition-irritants
          make-serious-condition serious-condition?
          make-external-error external-error?
          make-assertion-violation assertion-violation?
          make-who-condition who-condition? condition-who
          assertion-violation external-error
          simple-conditions
          make-condition-type
          error-object? read-error? file-error?
          error-object-message error-object-irritants)
  (import (scheme base)
          (only (srfi 1) every iota list-index)
          (srfi 222))
  (begin
    ;; Each descriptor is a fresh identity, even for the same name and fields.
    (define-record-type <condition-type>
      (descriptor name)
      descriptor?
      (name type-name))

    (define-record-type <simple-condition>
      (simple type slots)
      simple?
      (type simple-type)
      (slots simple-slots))

    (define (simple-condition? obj)
      (or (simple? obj) (and (not (compound? obj)) (error-object? obj))))

    (define (condition? obj)
      (or (simple-condition? obj)
          (and (compound? obj) (positive? (compound-length obj))
               (every simple-condition? (compound-subobjects obj)))))

    (define (condition first . rest)
      (unless (and (condition? first) (every condition? rest))
        (error "condition: expected conditions"))
      (if (null? rest) first (apply make-compound first rest)))

    (define (simple-conditions obj)
      (unless (condition? obj) (error "simple-conditions: expected a condition"))
      (compound-subobjects obj))

    (define (matching pred obj)
      (or (compound-access pred (lambda (x) x) #f obj)
          (error "no matching condition" obj)))

    (define (make-condition-type name fields)
      (define names (if (vector? fields) (vector->list fields) fields))
      (unless (and (symbol? name) (list? names))
        (error "make-condition-type: expected a symbol and a list or vector"))
      (let loop ((rest names))
        (unless (null? rest)
          (unless (and (symbol? (car rest)) (not (memq (car rest) (cdr rest))))
            (error "make-condition-type: expected distinct field names" fields))
          (loop (cdr rest))))
      (let ((type (descriptor name)) (arity (length names)))
        (define (construct . args)
          (unless (= arity (length args))
            (error "wrong number of condition fields" name))
          (simple type (list->vector args)))
        (define (instance? obj)
          (and (simple? obj) (eq? type (simple-type obj))))
        (define (predicate obj) (compound-predicate instance? obj))
        (define (accessor i)
          (lambda (obj)
            (vector-ref (simple-slots (matching instance? obj)) i)))
        (values type construct predicate (list->vector (map accessor (iota arity))))))

    (define (field-accessor fields accessors name)
      (let ((index (list-index (lambda (x) (eq? x name)) fields)))
        (unless index (error "unknown condition field" name))
        (vector-ref accessors index)))

    (define-syntax define-condition-type
      (syntax-rules ()
        ((_ name (constructor field ...) predicate (key accessor) ...)
         (define-values (name constructor predicate accessor ...)
           (let ((fields '(field ...)))
             (let-values (((type build matches? readers)
                           (make-condition-type 'name fields)))
               (values type build matches?
                       (field-accessor fields readers 'key) ...)))))))

    (define-condition-type &warning (make-warning) warning?)
    (define-condition-type &serious (make-serious-condition) explicit-serious?)
    (define-condition-type &external (make-external-error) explicit-external?)
    (define-condition-type &assertion (make-assertion-violation) assertion-violation?)
    (define-condition-type &who (make-who value) who-condition? (value condition-who))
    (define-condition-type &message (make-message text) explicit-message? (text message-text))
    (define-condition-type &irritants (make-irritants items) explicit-irritants? (items irritant-list))

    (define (make-who-condition who)
      (unless (or (symbol? who) (string? who) (procedure? who))
        (error "make-who-condition: expected a symbol, string or procedure"))
      (make-who who))

    (define (make-message-condition text)
      (unless (string? text) (error "make-message-condition: expected a string"))
      (make-message text))

    (define (make-irritants-condition items)
      (unless (list? items) (error "make-irritants-condition: expected a list"))
      (make-irritants items))

    (define (external-error? obj)
      (or (explicit-external? obj) (file-error? obj) (read-error? obj)))
    (define (serious-condition? obj)
      (or (explicit-serious? obj) (assertion-violation? obj)
          (explicit-external? obj) (error-object? obj)))

    ;; Search once in order across native errors and explicit components.
    (define (message-condition? obj) (or (explicit-message? obj) (error-object? obj)))
    (define (irritants-condition? obj) (or (explicit-irritants? obj) (error-object? obj)))
    (define (condition-field obj pred native-field field)
      (let ((part (matching (lambda (x) (and (not (compound? x)) (pred x))) obj)))
        (if (error-object? part) (native-field part) (field part))))
    (define (condition-message obj)
      (condition-field obj message-condition? error-object-message message-text))
    (define (condition-irritants obj)
      (condition-field obj irritants-condition? error-object-irritants irritant-list))

    (define (raise-condition kind who message irritants)
      (let ((detail (condition (make-message-condition message)
                               (make-irritants-condition irritants))))
        (raise (if who
                   (condition kind (make-who-condition who) detail)
                   (condition kind detail)))))

    (define (assertion-violation who message . irritants)
      (raise-condition (make-assertion-violation) who message irritants))
    (define (external-error who message . irritants)
      (raise-condition (make-external-error) who message irritants))))
