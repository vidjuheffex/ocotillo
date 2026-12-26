;; Dynamic scope lets applications authorize individual documents and DTDs.
;; Keep the parsers independent of the host's network and file APIs.
(define-library (ssax private resource)
  (export current-xml-resource-loader current-xml-base-uri
          call-with-xml-document open-input-resource)
  (import (scheme base)
          (only (srfi 275 uri) string->uri uri->string)
          (only (srfi 275 normalize) resolve-uri))
  (begin
    (define current-xml-resource-loader (make-parameter #f))
    (define current-xml-base-uri (make-parameter #f))

    (define (resolve reference)
      (let ((base (current-xml-base-uri)))
        (if base
            (uri->string (resolve-uri (string->uri base) (string->uri reference)))
            reference)))

    (define (load-resource purpose uri)
      (let* ((loader (current-xml-resource-loader))
             (result (and loader (loader purpose uri))))
        (unless (or (not result)
                    (and (pair? result) (memq (car result) '(xml html))
                         (string? (cdr result))))
          (error "Invalid XML resource loader result" uri))
        result))

    ;; An unavailable external subset leaves the internal ID declarations intact.
    (define (open-input-resource reference)
      (and (current-xml-resource-loader)
           (let ((data (load-resource 'dtd (resolve reference))))
             (and data (open-input-string (cdr data))))))

    (define (call-with-xml-document reference parse)
      (unless (current-xml-resource-loader)
        (error "XML resource loading is disabled" reference))
      (let* ((uri (resolve reference))
             (data (load-resource 'document uri)))
        (and data
             (parameterize ((current-xml-base-uri uri))
               (call-with-port (open-input-string (cdr data))
                 (lambda (port) (parse port (car data) uri)))))))))
