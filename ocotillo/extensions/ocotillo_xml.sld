;;> Opt in to XML document and external DTD access with a scoped loader.
(define-library (ocotillo xml)
  (export current-xml-resource-loader current-xml-base-uri
          fetch-xml-resource read-xml-resource)
  (import (scheme base) (scheme char) (scheme file)
          (only (srfi 152) string-index string-suffix? string-trim-both)
          (only (ssax private resource) current-xml-resource-loader current-xml-base-uri)
          (ocotillo fetch))
  (begin
    (define (resource-type name content-type)
      (let* ((mime (and content-type
                        (string-downcase
                          (string-trim-both
                            (substring content-type 0
                              (or (string-index content-type (lambda (c) (char=? c #\;)))
                                  (string-length content-type)))))))
             (path (string-downcase
                     (substring name 0
                       (or (string-index name (lambda (c) (memv c '(#\? #\#))))
                           (string-length name))))))
        (cond
          ((equal? mime "text/html") 'html)
          ((and mime (or (string-suffix? "+xml" mime)
                         (member mime '("text/xml" "application/xml")))) 'xml)
          ((or (string-suffix? ".html" path) (string-suffix? ".htm" path)) 'html)
          (else 'xml))))

    (define (decode bytes)
      (utf8->string bytes
        (if (and (>= (bytevector-length bytes) 3)
                 (= (bytevector-u8-ref bytes 0) #xef)
                 (= (bytevector-u8-ref bytes 1) #xbb)
                 (= (bytevector-u8-ref bytes 2) #xbf))
            3 0)))

    ;;> Retrieve one authorized HTTP(S) URI. Reject redirects and bound
    ;;> the decoded body to the Fetch parameter or 8 MiB by default.
    (define (fetch-xml-resource uri)
      (let* ((limit (or (fetch-max-response-bytes) 8388608))
             (response (fetch uri `((redirect . error) (max-response-bytes . ,limit))))
             (bytes (response-bytevector response)))
        (and (response-ok? response)
             (not (response-redirected? response))
             (cons (resource-type uri (headers-ref (response-headers response) "content-type"))
                   (decode bytes)))))

    ;;> Read a trusted local UTF-8 path chosen by the application.
    (define (read-xml-resource path)
      (and (file-exists? path)
           (call-with-port (open-binary-input-file path)
             (lambda (port)
               (let ((out (open-output-bytevector)))
                 (let loop ()
                   (let ((chunk (read-bytevector 8192 port)))
                     (if (eof-object? chunk)
                         (cons (resource-type path #f) (decode (get-output-bytevector out)))
                         (begin (write-bytevector chunk out) (loop))))))))))))
