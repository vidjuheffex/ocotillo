;; Observe the native SRFI 128 hash/equality relationship. Hash integers
;; are implementation-dependent, so only compare the relation within a run.
;; The Ocotillo test requires OK. The independent Gauche run reports any
;; difference explicitly instead of treating another implementation as an oracle.
(import (scheme base) (scheme write) (scheme process-context)
        (only (srfi 128) number-hash))

(define exact-key 3/8)
(define inexact-key 0.375)
(unless (= exact-key inexact-key)
  (error "probe requires numerically equal keys"))
(define exact-hash (number-hash exact-key))
(define inexact-hash (number-hash inexact-key))
(write (list 'numeric-equality (= exact-key inexact-key)
             'exact-hash exact-hash 'inexact-hash inexact-hash
             'same-hash (= exact-hash inexact-hash)))
(newline)
(display (if (= exact-hash inexact-hash)
             "SRFI128-NUMERIC-HASH OK"
             "SRFI128-NUMERIC-HASH DIVERGENCE"))
(newline)
(exit 0)
