;;> Futures for threads, asyncio and cooperative browser tasks. The proposed
;;> SRFI 290 revision separates eager and lazy creation. Both capture
;;> the parameter bindings at creation. Timed retrieval raises on expiry
;;> unless a timeout thunk is supplied.
;;>
;;> \codeblock{
;;> (import (scheme base) (srfi 290))
;;> (define job (make-lazy-future (lambda () (* 6 7))))
;;> (future-ready? job) ; => #f
;;> (touch job 0 (lambda () 'pending)) ; => pending or 42
;;> (await job) ; => 42
;;> }
(define-library (srfi 290)
  (export make-eager-future make-lazy-future touch async spawn await
          await-all future? future-ready? future-on-ready!)
  (import (scheme base) (ocotillo future core)
          (only (ocotillo executors) current-executor executor-submit!)
          (prefix ocotillo.runtime.cooperative host-)
          (only ocotillo.runtime.eager_workers start-worker)
          (only (scheme inexact) finite?)
          (only (srfi 18) make-thread thread-start!
                          make-mutex mutex-lock! mutex-unlock! time?))
  (begin
    ;; Serialize activation, not execution or joining. Concurrent demand
    ;; for a lazy future must never start its worker twice.
    (define (ensure-started! f)
      (let ((lock (future-lock f)))
        (dynamic-wind
          (lambda () (mutex-lock! lock))
          (lambda ()
            (unless (future-started? f)
              (thread-start! (future-worker f))
              (future-started-set! f #t)))
          (lambda () (mutex-unlock! lock)))))

    ;;> Create a dormant future. The first demand starts its worker.
    (define (make-lazy-future thunk)
      (unless (procedure? thunk) (error "expected a future thunk" thunk))
      (wrap-future (make-thread (future-runner thunk)) (make-mutex) #f))

    (define (submit-eager pool thunk)
      (or (executor-submit! pool thunk 0)
          (error "current executor is full")))

    (define (start-native thunk)
      (wrap-future (start-worker (future-runner thunk)) (make-mutex) #t))

    ;;> Schedule a future before returning, using the selected executor if any.
    (define (make-eager-future thunk)
      (unless (procedure? thunk) (error "expected a future thunk" thunk))
      (let ((pool (current-executor)))
        (if pool (submit-eager pool thunk) (start-native thunk))))

    (define start-host (host-eager start-native make-pending-future))
    (define (start-async thunk)
      (let ((pool (current-executor)))
        (if pool (submit-eager pool thunk) (start-host thunk))))

    ;;> Alias of \code{make-eager-future}.
    (define spawn make-eager-future)

    ;;> Evaluate a body asynchronously and return an eager future. An explicit
    ;;> current-executor takes priority over host scheduling. Otherwise a running
    ;;> asyncio loop takes priority over workers. Use \code{spawn} for blocking desktop work.
    (define-syntax async
      (syntax-rules ()
        ((_ first rest ...) (start-async (lambda () first rest ...)))))

    ;;> Test whether a future has completed (successfully or exceptionally)
    ;;> without waiting. An unstarted lazy future returns #f and is not started.
    (define (future-ready? f)
      (procedure? ((future-wait f) 0)))

    ;;> Experimental. Call proc with f once its outcome is available, possibly
    ;;> before registration returns. Return an idempotent withdrawal procedure.
    ;;> Registration leaves lazy futures dormant. Delivery runs outside
    ;;> publication locks with unspecified thread and parameter bindings.
    (define (future-on-ready! f proc)
      (unless (and (future? f) (procedure? proc))
        (error "future-on-ready! expects a future and a procedure"))
      ((future-register f)
        (lambda ()
          ;; A failed observer cannot change the outcome or suppress its peers.
          (guard (reason (else #f)) (proc f) #t))))

    (define (wait-timeout value)
      (cond ((eq? value #f) #f)
            ((time? value) value)
            ((and (real? value) (finite? value) (>= value 0))
             (inexact value))
            (else (error "invalid future timeout" value))))

    ;;> Wait for a future and return its values, or raise its exception.
    ;;> The optional timeout is a nonnegative finite interval in seconds,
    ;;> an absolute SRFI 18 time, or #f for an unlimited wait. On timeout,
    ;;> tail-call the supplied timeout thunk in the caller or raise by default.
    ;;> Even a zero timeout demands a lazy future. Poll with future-ready?
    ;;> to leave it dormant.
    (define (touch f . options)
      (when (and (pair? options) (pair? (cdr options))
                 (pair? (cddr options)))
        (error "touch expects at most two optional arguments" options))
      (let ((timeout (wait-timeout (if (null? options) #f (car options))))
            (on-timeout (if (and (pair? options) (pair? (cdr options)))
                            (cadr options)
                            (lambda () (error "future wait timed out" f)))))
        (unless (procedure? on-timeout)
          (error "expected a timeout thunk" on-timeout))
        (ensure-started! f)
        ;; Worker outcomes are procedures, including a successful #f.
        ;; Select the thunk after joining and invoke it outside all locks.
        (let ((outcome (host-wait (future-wait f) timeout)))
          (if outcome (outcome) (on-timeout)))))

    (host-register-wait touch future-on-ready! wait-timeout)

    ;;> Alias of \code{touch}, including its optional timeout thunk.
    (define await touch)

    ;;> Start all lazy futures in a proper list, then collect the results in
    ;;> list order. Each future must yield one value. A failed future raises
    ;;> its exception when reached; the other futures are not cancelled.
    (define (await-all tasks)
      (unless (list? tasks) (error "await-all expects a proper list"))
      (for-each (lambda (task)
                  (unless (future? task)
                    (error "await-all expects futures" task)))
                tasks)
      (for-each ensure-started! tasks)
      (let loop ((remaining tasks) (results '()))
        (if (null? remaining)
            (reverse results)
            ;; R7RS does not require an arity-mismatch error from
            ;; let-values. Validate the result count explicitly.
            (let ((returned (call-with-values
                                (lambda () (await (car remaining)))
                              list)))
              (unless (and (pair? returned) (null? (cdr returned)))
                (error "await-all expects one value per future" (car remaining)))
              (loop (cdr remaining) (cons (car returned) results))))))))
