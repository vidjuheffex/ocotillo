(import (scheme base) (srfi 64) (srfi 290) (ocotillo executors)
        (only (ocotillo python) run-asyncio)
        (only asyncio get-running-loop)
        (only threading get-ident))

(test-begin "run-asyncio")

(define (asyncio-load-data)
  (async (+ 20 22)))

(define (asyncio-main)
  (await (asyncio-load-data)))

(test-equal "standalone entry can await a Scheme helper" 42 (run-asyncio asyncio-main))
(test-equal "child and parent keep the same loop and owner" '(#t #t #t)
  (let ((owner (get-ident)))
    (run-asyncio
      (lambda ()
        (let* ((loop (get-running-loop))
               (child (await (async (get-running-loop)))))
          (list (eq? loop child) (eq? loop (get-running-loop)) (= owner (get-ident))))))))
(test-equal "worker completion resumes the root" 42
  (run-asyncio (lambda () (+ 1 (await (spawn (lambda () 41)))))))
(test-equal "multiple values" '(1 2)
  (call-with-values (lambda () (run-asyncio (lambda () (await (async (values 1 2)))))) list))
(test-equal "no values" '()
  (call-with-values (lambda () (run-asyncio (lambda () (values)))) list))
(test-eq "false result" #f (run-asyncio (lambda () #f)))
(test-eq "original failure reaches the caller" 'broken
  (guard (reason (else reason))
    (run-asyncio (lambda () (await (async (raise 'broken)))))))
(let ((p (make-parameter 0)))
  (parameterize ((p 10))
    (test-equal "child snapshots and root bindings survive a wait" '(10 20)
      (run-asyncio
        (lambda ()
          (let ((f (async (p))))
            (p 20)
            (list (await f) (p))))))
    (test-equal "caller binding restored" 10 (p))))
(test-error "reject a non-procedure" #t (run-asyncio 42))
(test-error "reject a nested loop" #t (run-asyncio (lambda () (run-asyncio asyncio-main))))
(test-equal "fresh run after errors" 42 (run-asyncio asyncio-main))

(call-with-executor (make-bounded-executor 1)
  (lambda (pool)
    (test-assert "explicit executor overrides asyncio for the producer"
      (run-asyncio
        (lambda ()
          (let ((owner (get-ident)))
            (parameterize ((current-executor pool))
              (and (not (= owner (await (async (get-ident)))))
                   (= owner (get-ident))))))))))

(test-end "run-asyncio")
