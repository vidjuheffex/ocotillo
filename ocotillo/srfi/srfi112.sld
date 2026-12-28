(define-library (srfi 112)
  (export implementation-name implementation-version cpu-architecture
          machine-name os-name os-version)
  (import (scheme base)
          (only ocotillo.runtime.system_interface implementation-version host-info))
  (begin
    (define (implementation-name) "Ocotillo")
    (define (cpu-architecture) (host-info "machine"))
    (define (machine-name) (host-info "node"))
    (define (os-name) (host-info "system"))
    (define (os-version) (host-info "release"))))
