(define-library (worker fixture)
  (export (rename change! set-day!) day wait-for-release fail unsupported)
  (import (scheme base) (scheme file) (only (srfi 18) thread-sleep!))
  (begin
    (define current 10)
    (define (day) current)
    (define (change! n) (set! current n) current)
    (define (fail) (error "failed in worker"))
    (define (unsupported) day)
    ;; The subprocess owns a temporary working directory. Files let the
    ;; test hold a real interpreter busy without sharing any Scheme state.
    (define (wait-for-release)
      (close-output-port (open-output-file "started"))
      (let loop ((remaining 1000))
        (cond ((file-exists? "release") 'finished)
              ((zero? remaining) (error "release watchdog"))
              (else (thread-sleep! 0.01) (loop (- remaining 1))))))))
