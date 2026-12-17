;; Shared by (scheme base) and (srfi 222). Keep the record and ordered
;; lookup below both libraries so base can recognize embedded errors.
(define-library (ocotillo compound)
  (export wrap compound? compound-items compound-access compound-predicate)
  (import ocotillo.lang.core ocotillo.lang.dot_syntax
          (rename (only ocotillo.runtime.arithmetic add num_eq) (add +) (num_eq =))
          (rename (only ocotillo.runtime.pairs vector_length vector_ref)
                  (vector_length vector-length) (vector_ref vector-ref)))
  (begin
    (define-syntax define-record-type
      (er-macro-transformer ocotillo.lang.derived..define_record_type))

    (define-record-type <compound>
      (wrap items)
      compound?
      (items compound-items))

    ;; A matching subobject or accessor result may itself be #f.
    (define (compound-access predicate accessor default obj)
      (if (predicate obj)
          (accessor obj)
          (if (compound? obj)
              (let ((items (compound-items obj)))
                (let loop ((i 0))
                  (if (= i (vector-length items))
                      default
                      (let ((item (vector-ref items i)))
                        (if (predicate item) (accessor item) (loop (+ i 1)))))))
              default)))

    (define (compound-predicate pred obj)
      (compound-access pred (lambda (match) #t) #f obj))))
