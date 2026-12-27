;;> Re-exports the SRFI 291 draft interface.
(define-library (ocotillo fetch)
  (export fetch make-request request? request-url request-method request-headers
          request-clone request-body request-body-used? request-bytevector
          request-text request-json request-form-data request-signal
          make-abort-controller abort-controller? abort-controller-signal abort!
          abort-signal? abort-signal-aborted? abort-signal-timeout abort-signal-any
          abort-error? timeout-error?
          make-form-data form-data? form-data-append! form-data-set! form-data-delete!
          form-data-ref form-data-values form-data->alist
          make-form-file form-file? form-file-name form-file-type form-file-bytevector
          make-headers headers? headers-ref headers-values headers-contains? headers->alist
          headers-append! headers-set! headers-delete!
          response? response-url response-status response-status-text response-ok?
          response-redirected? response-headers response-body response-body-used?
          response-bytevector response-text response-json response-form-data response-clone fetch-error?
          fetch-redirect-mode fetch-redirect-limit fetch-max-response-bytes)
  (import (srfi 291)))
