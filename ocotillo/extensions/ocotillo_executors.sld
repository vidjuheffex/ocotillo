;;> Bounded FIFO dispatch for desktop threads or cooperative browser tasks. Retrieve results
;;> with \code{await} or \code{await-all} from \code{(ocotillo futures)}.
(define-library (ocotillo executors)
  (export make-worker-local current-executor make-bounded-executor executor? executor-submit! executor-shutdown!
          executor-shutdown? executor-terminated? executor-await-termination!
          call-with-executor)
  (import (scheme base) (only (scheme inexact) finite?)
          (only (srfi 18) make-mutex time?)
          (only (ocotillo future core) wrap-future future-runner)
          (prefix ocotillo.runtime.worker_local local-)
          (prefix ocotillo.runtime.executors rt-))
  (begin
    (define (optional args)
      (cond ((null? args) #f)
            ((null? (cdr args)) (car args))
            (else (error "expected at most one optional argument"))))

    (define (timeout args)
      (let ((t (optional args)))
        (unless (or (eq? t #f) (time? t)
                    (and (real? t) (>= t 0) (or (exact? t) (finite? t))))
          (error "invalid executor timeout" t))
        t))

    ;;> Return a zero-argument procedure. Its first call on each worker
    ;;> invokes initialize. Retirement calls cleanup with that worker's value.
    (define (make-worker-local initialize cleanup)
      (unless (and (procedure? initialize) (procedure? cleanup))
        (error "make-worker-local expects two procedures"))
      (local-make-worker-local initialize cleanup))

    ;;> Create an executor with n slots. The optional backlog is unlimited
    ;;> by default. Zero permits admission only when a slot is free.
    (define (make-bounded-executor n . args)
      (let ((q (optional args)))
        (unless (and (exact-integer? n) (positive? n)
                     (or (eq? q #f) (and (exact-integer? q) (>= q 0))))
          (error "invalid executor bounds" n q))
        (rt-make-executor n q)))

    ;;> Recognize an executor in any state.
    (define (executor? obj) (rt-executor-q obj))

    ;;> Choose the executor for eager futures in this dynamic extent.
    ;;> The default #f leaves scheduling to the host and runtime.
    (define current-executor
      (make-parameter #f
        (lambda (value)
          (unless (or (eq? value #f) (executor? value))
            (error "expected an executor or #f" value))
          value)))

    ;; The executor owns activation even while the job is queued.
    (define (managed-future worker) (wrap-future worker (make-mutex) #t))

    ;;> Return a future or #f on admission timeout. Closed admission signals.
    ;;> Timing out while awaiting the returned future raises unless you
    ;;> supply a timeout thunk. Neither wait can bypass the slot bound.
    (define (executor-submit! e thunk . args)
      (unless (procedure? thunk) (error "expected thunk" thunk))
      (rt-submit e (future-runner thunk) managed-future (timeout args)))

    ;;> Close admission and let accepted work drain.
    (define (executor-shutdown! e) (rt-shutdown e))
    ;;> Test whether admission has closed.
    (define (executor-shutdown? e) (rt-closed e))
    ;;> Test whether admission has closed and job workers have finished cleanup.
    (define (executor-terminated? e) (rt-await-termination e 0))
    ;;> Wait for termination, returning #f on timeout. Accept seconds,
    ;;> an SRFI 18 deadline or #f.
    (define (executor-await-termination! e . args)
      (rt-await-termination e (timeout args)))

    ;;> Call proc with e. Close and drain e on every dynamic exit.
    (define (call-with-executor e proc)
      (unless (and (executor? e) (procedure? proc))
        (error "expected executor and procedure" e proc))
      (dynamic-wind
        (lambda () #f)
        (lambda () (proc e))
        (lambda ()
          (executor-shutdown! e)
          (executor-await-termination! e))))))
