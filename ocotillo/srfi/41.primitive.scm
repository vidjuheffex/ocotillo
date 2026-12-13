;; Adapt the SRFI 41 primitive representation to existing R7RS delay-force.
;; Stream heads and tails are independently delayed, and forcing chains
;; uses Ocotillo's iterative, memoizing promise implementation.
(define-record-type <stream>
  (make-stream promise) stream?
  (promise stream-promise))
(define-record-type <stream-null>
  (make-stream-null) %stream-null?)
(define-record-type <stream-pair>
  (make-stream-pair head tail) %stream-pair?
  (head %stream-car)
  (tail %stream-cdr))

(define stream-null (make-stream (make-promise (make-stream-null))))

(define-syntax stream-cons
  (syntax-rules ()
    ((_ object tail)
     (make-stream (make-promise
       (make-stream-pair (delay object)
                         (make-stream (delay-force (stream-promise tail)))))))))

(define (stream-null? s)
  (and (stream? s) (%stream-null? (force (stream-promise s)))))

(define (stream-pair? s)
  (and (stream? s) (%stream-pair? (force (stream-promise s)))))

(define (stream-car s)
  (unless (stream-pair? s) (error "stream-car: expected nonempty stream" s))
  (force (%stream-car (force (stream-promise s)))))

(define (stream-cdr s)
  (unless (stream-pair? s) (error "stream-cdr: expected nonempty stream" s))
  (%stream-cdr (force (stream-promise s))))

(define-syntax stream-lambda
  (syntax-rules ()
    ((_ formals body0 body1 ...)
     (lambda formals
       (make-stream
         (delay-force (stream-promise (let () body0 body1 ...))))))))
