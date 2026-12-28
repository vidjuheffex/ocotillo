;;> Bind a desktop event loop for SRFI 290 tasks. Importing the library
;;> leaves the current scheduler unchanged.
(define-library (ocotillo scheduler)
  (export scheduler-required? make-scheduler current-scheduler with-scheduler)
  (import (scheme base) (only (ocotillo classes) define-class)
          (only builtins object)
          (prefix ocotillo.runtime.scheduler_runtime rt-))
  (begin
    ;; Keep the Python host protocol behind the three Scheme procedures.
    (define-class (timer stop) (object)
      (ivars (cancel! stop))
      (methods (cancel () (cancel!))))

    (define-class (adapter soon post later) (object)
      (ivars (enqueue soon) (enqueue-from-thread post) (schedule later))
      (methods
        (call-soon (callback) (enqueue callback))
        (call-soon-threadsafe (callback) (enqueue-from-thread callback))
        (call-later (seconds callback)
          (let ((stop (schedule seconds callback)))
            (unless (procedure? stop)
              (error "call-later must return a cancellation thunk" stop))
            (make-timer stop)))))

    ;;> Make a scheduler from three procedures. The first two queue a thunk
    ;;> on the owner thread, the second from any thread. The third takes a
    ;;> delay in seconds and a thunk, and returns a thunk to cancel the timer.
    ;;> Queue callbacks for a later turn, even on the owner thread.
    (define (make-scheduler call-soon call-soon-threadsafe call-later)
      (unless (and (procedure? call-soon) (procedure? call-soon-threadsafe)
                   (procedure? call-later))
        (error "make-scheduler expects three procedures"))
      (make-adapter call-soon call-soon-threadsafe call-later))

    ;;> Return #f only when the compiler proves that a host may call
    ;;> this procedure directly without a scheduler boundary. Unknown
    ;;> procedures and indirect calls conservatively return #t.
    (define (scheduler-required? proc)
      (unless (procedure? proc) (error "expected a procedure" proc))
      (rt-scheduler-required proc))

    ;;> Return the bound host or running desktop asyncio loop, or \code{#f}
    ;;> when no desktop scheduler is active.
    (define (current-scheduler) (rt-current))

    ;;> Call \var{thunk} with \var{scheduler} selected for new async tasks.
    ;;> Return its values and restore the caller's scheduler on exit.
    ;;> The host remains responsible for driving its event loop.
    (define (with-scheduler scheduler thunk)
      (unless (procedure? thunk) (error "with-scheduler expects a thunk" thunk))
      (let ((scope #f))
        (dynamic-wind
          (lambda () (set! scope (rt-enter scheduler)))
          thunk
          (lambda () (rt-leave scope)))))))
