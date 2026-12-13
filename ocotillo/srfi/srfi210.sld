;;> Multiple-value application, collection, assignment and composition.
(define-library (srfi 210)
  (export apply/mv call/mv list/mv vector/mv box/mv value/mv coarity
          set!-values with-values case-receive bind/mv
          list-values vector-values box-values value identity
          compose-left compose-right map-values bind/list bind/box bind)
  (import (scheme base) (scheme case-lambda) (srfi 195))
  (begin
    (define-syntax apply/mv
      (syntax-rules ()
        ((_ operator first rest ...)
         (let ((proc operator))
           (apply/mv-collect proc () first rest ...)))))
    (define-syntax apply/mv-collect
      (syntax-rules ()
        ((_ proc (arg ...) producer)
         (call-with-values (lambda () producer)
           (lambda rest (apply proc arg ... rest))))
        ((_ proc (arg ...) operand next ...)
         (let ((item operand))
           (apply/mv-collect proc (arg ... item) next ...)))))
    (define-syntax call/mv
      (syntax-rules ()
        ((_ consumer producer ...)
         (let ((proc consumer))
           (call/mv-collect proc () producer ...)))))
    (define-syntax call/mv-collect
      (syntax-rules ()
        ((_ proc (group ...))
         (apply proc (append group ...)))
        ((_ proc (group ...) producer rest ...)
         (call-with-values (lambda () producer)
           (lambda items (call/mv-collect proc (group ... items) rest ...))))))
    (define-syntax list/mv
      (syntax-rules () ((_ arg ...) (apply/mv list arg ...))))
    (define-syntax vector/mv
      (syntax-rules () ((_ arg ...) (apply/mv vector arg ...))))
    (define-syntax box/mv
      (syntax-rules () ((_ arg ...) (apply/mv box arg ...))))
    (define-syntax value/mv
      (syntax-rules () ((_ index arg ...) (apply/mv value index arg ...))))
    (define-syntax coarity
      (syntax-rules () ((_ producer) (call-with-values (lambda () producer) (lambda args (length args))))))
    (define-syntax set!-values
      (syntax-rules ()
        ((_ formals producer)
         (assign-values formals () () producer))))
    (define-syntax assign-values
      (syntax-rules ()
        ((_ () (target ...) (temp ...) producer)
         (call-with-values (lambda () producer)
           (lambda (temp ...) (set! target temp) ... #f)))
        ((_ (first . rest) (target ...) (temp ...) producer)
         (assign-values rest (target ... first) (temp ... slot) producer))
        ((_ tail (target ...) (temp ...) producer)
         (call-with-values (lambda () producer)
           (lambda (temp ... . remaining)
             (set! target temp) ...
             (set! tail remaining)
             #f)))))
    (define-syntax with-values
      (syntax-rules () ((_ producer consumer) (call/mv consumer producer))))
    (define-syntax case-receive
      (syntax-rules () ((_ producer clause ...) (with-values producer (case-lambda clause ...)))))
    (define-syntax bind/mv
      (syntax-rules () ((_ producer transducer ...) (bind/list (list/mv producer) transducer ...))))
    (define (list-values items) (apply values items))
    (define (vector-values vec) (list-values (vector->list vec)))
    (define box-values unbox)
    (define (value index . items)
      (unless (and (exact-integer? index) (<= 0 index) (< index (length items)))
        (error "value: index out of range" index))
      (list-ref items index))
    (define identity values)
    (define (compose-left . transducers)
      (if (null? transducers) identity
          (if (null? (cdr transducers)) (car transducers)
              (lambda args (apply bind/list args transducers)))))
    (define (compose-right . transducers)
      (apply compose-left (reverse transducers)))
    (define (map-values proc)
      (lambda args (list-values (map proc args))))
    (define (bind/list items . transducers)
      (let loop ((items items) (rest transducers))
        (cond ((null? rest) (list-values items))
              ((null? (cdr rest)) (apply (car rest) items))
              (else (loop (list/mv (apply (car rest) items)) (cdr rest))))))
    (define (bind/box b . transducers)
      (apply bind/list (list/mv (unbox b)) transducers))
    (define (bind obj . transducers)
      (apply bind/list (list obj) transducers))))
