(define-library (srfi 193)
  (export command-line command-name command-args script-file script-directory)
  (import (scheme base)
          (prefix (scheme process-context) process:)
          (only ocotillo.runtime.system_interface command-name script-file script-directory))
  (begin
    (define (command-line)
      (if (script-file) (process:command-line) '("")))
    (define (command-args) (cdr (command-line)))))
