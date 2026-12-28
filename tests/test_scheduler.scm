(import (scheme base) (srfi 64) (srfi 290)
        (ocotillo scheduler) (only (ocotillo python) run-asyncio))

(test-begin "ocotillo scheduler")
(test-assert "library discovery" (cond-expand ((library (ocotillo scheduler)) #t) (else #f)))
(test-eq "import does not install a loop" #f (current-scheduler))
(test-error "check enqueue" #t (make-scheduler #f values values))
(test-error "check thread-safe enqueue" #t (make-scheduler values #f values))
(test-error "check timer" #t (make-scheduler values values #f))
(test-error "check scheduler" #t (with-scheduler 1 (lambda () 'bad)))

;; A deterministic owner-thread queue. Only this thread produces events here.
(let* ((queue '()) (timers '()) (stops 0) (posts 0)
       (enqueue (lambda (callback) (set! queue (append queue (list callback)))))
       (post (lambda (callback) (set! posts (+ posts 1)) (enqueue callback)))
       (later (lambda (seconds callback)
                (set! timers (cons (cons seconds callback) timers))
                (lambda () (set! stops (+ stops 1)))))
       (step (lambda () (let ((callback (car queue))) (set! queue (cdr queue)) (callback))))
       (host (make-scheduler enqueue post later))
       (other (make-scheduler enqueue post later)))
  (test-error "check thunk" #t (with-scheduler host #f))
  (test-equal "multiple values" '(1 2)
    (call-with-values (lambda () (with-scheduler host (lambda () (values 1 2)))) list))
  (test-eq "nested error restores outer host" host
    (with-scheduler host
      (lambda ()
        (guard (e (else (current-scheduler)))
          (with-scheduler other (lambda () (raise 'failed)))))))
  (test-eq "escape from scheduler scope" host
    (call/cc (lambda (exit)
               (with-scheduler host (lambda () (exit (current-scheduler)))))))
  (test-eq "escape restores caller" #f (current-scheduler))
  (let ((job (with-scheduler host
               (lambda ()
                 (async
                   (let ((answer
                           (with-scheduler other
                             (lambda ()
                               (let ((child (await (async (current-scheduler)) 5)))
                                 (and (eq? child other) (eq? (current-scheduler) other)))))))
                     (and answer (eq? (current-scheduler) host))))))))
    (test-eq "caller restored before first turn" #f (current-scheduler))
    (test-assert "deferred start" (not (future-ready? job)))
    (step)
    (test-equal "timer receives seconds" 5.0 (caar timers))
    (test-eq "suspension keeps nested binding private" #f (current-scheduler))
    (step)
    (test-equal "ready delivery posted" 1 posts)
    (step)
    (test-assert "nested binding survives await and restores original host" (await job 0))
    (test-equal "timer cancelled once" 1 stops)
    ((cdar timers))
    (test-equal "stale timer is harmless" 1 stops)
    (test-eq "finished caller" #f (current-scheduler)))
  (let ((job (with-scheduler host
               (lambda () (async (await (async 42) 1 (lambda () 'timeout)))))))
    (step)
    ((cdar timers))
    (test-eq "host timer wakes task" 'timeout (await job 0))
    (step)
    (test-assert "late completion was withdrawn" (null? queue)))
  (let* ((bad (make-scheduler enqueue post (lambda (seconds callback) #f)))
         (job (with-scheduler bad
                (lambda () (async (await (async 42) 1))))))
    (step)
    (test-error "timer must supply cancellation" #t (await job 0))
    (step)
    (test-assert "bad timer also withdraws readiness" (null? queue)))
  (test-assert "explicit binding takes precedence over asyncio"
    (run-asyncio
      (lambda ()
        (let ((native (current-scheduler)))
          (and native
               (eq? host (with-scheduler host current-scheduler))
               (eq? native (with-scheduler native (lambda () (await (async (current-scheduler))))))
               (eq? native (current-scheduler))))))))
(test-eq "no binding leaks out of asyncio" #f (current-scheduler))
(test-end "ocotillo scheduler")
