;;> Experimental isolated workers for named Scheme calls. Desktop Python
;;> uses subinterpreters on CPython 3.14 and spawned processes on 3.12–3.13.
;;> The browser REPL uses JSPI and nested Web Workers.
;;> Results are ordinary futures from \code{(ocotillo futures)}.
(define-library (ocotillo workers)
  (export make-worker-pool worker-pool? worker-submit! worker-transferable?
          worker-cancel-pending! worker-shutdown! worker-shutdown?
          worker-terminated? worker-await-termination! call-with-worker-pool)
  (import (scheme base) (only (scheme inexact) finite?)
          (only (srfi 18) make-mutex time?)
          (only (ocotillo future core) make-pending-future)
          (prefix ocotillo.runtime.workers rt-))
  (begin
    (define (optional args)
      (cond ((null? args) #f)
            ((null? (cdr args)) (car args))
            (else (error "expected at most one optional argument"))))

    (define (timeout args)
      (let ((t (optional args)))
        (unless (or (eq? t #f) (time? t)
                    (and (real? t) (>= t 0) (or (exact? t) (finite? t))))
          (error "invalid worker timeout" t))
        t))

    ;;> Create up to n isolated workers. The optional backlog defaults to
    ;;> unlimited (#f). A finite backlog q limits outstanding jobs to n + q.
    (define (make-worker-pool n . args)
      (let ((q (optional args)))
        (unless (and (exact-integer? n) (positive? n)
                     (or (eq? q #f) (and (exact-integer? q) (>= q 0))))
          (error "invalid worker pool bounds" n q))
        (rt-make-pool n q)))

    ;;> Recognize an isolated worker pool, including after termination.
    (define (worker-pool? value) (rt-pool-q value))

    ;;> Check whether a value can be copied across the interpreter boundary.
    (define (worker-transferable? value) (rt-transferable-q value))

    ;; A native completion callback publishes the outcome. Demand must
    ;; never start another thread or submit a second copy of the job.
    (define (managed-future wait register)
      (make-pending-future #f (make-mutex) #t wait register))

    ;;> Call a named export with a snapshot of the argument list. Return a
    ;;> future, or #f on admission timeout. A closed pool signals an error.
    (define (worker-submit! pool library name arguments . options)
      (rt-submit pool library name arguments managed-future (timeout options)))

    ;;> Cancel jobs still in the pool queue and return the number cancelled.
    ;;> Their futures become ready and raise on retrieval.
    (define (worker-cancel-pending! pool) (rt-cancel-pending pool))

    ;;> Close admission without waiting. Accepted work drains by default.
    (define (worker-shutdown! pool) (rt-shutdown pool))
    ;;> Test whether admission has closed.
    (define (worker-shutdown? pool) (rt-closed pool))
    ;;> Test whether the pool is closed and all outcomes have been published.
    (define (worker-terminated? pool) (rt-await-termination pool 0))
    ;;> Wait for termination, returning #f on timeout. Accept seconds,
    ;;> an absolute SRFI 18 deadline or #f.
    (define (worker-await-termination! pool . options)
      (rt-await-termination pool (timeout options)))

    ;;> Call proc with pool, closing and draining it on each dynamic exit.
    (define (call-with-worker-pool pool proc)
      (unless (and (worker-pool? pool) (procedure? proc))
        (error "expected worker pool and procedure" pool proc))
      (dynamic-wind
        (lambda () #f)
        (lambda () (proc pool))
        (lambda ()
          (worker-shutdown! pool)
          (worker-await-termination! pool))))))
