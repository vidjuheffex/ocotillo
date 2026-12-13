;;> SRFI 124 ephemerons. Native mutable/immutable pairs, Scheme records,
;;> mutable strings and ephemerons own conditional associations, so cyclic
;;> garbage collection can break them even when the datum points to the key.
;;> Other keys (including Python vectors, bytevectors, foreign objects and
;;> logical random-access pair views) use SRFI 124's permitted nonbreaking
;;> fallback. Collection timing and breaking are never guaranteed.
;;> This is the withdrawn Red Edition interface, not SRFI 254's guardians.
(define-library (srfi 124)
  (export (rename make_ephemeron make-ephemeron)
          (rename ephemeron_q ephemeron?)
          (rename ephemeron_broken_q ephemeron-broken?)
          (rename ephemeron_key ephemeron-key)
          (rename ephemeron_datum ephemeron-datum)
          (rename reference_barrier reference-barrier))
  (import (only ocotillo.runtime.ephemerons
                make_ephemeron ephemeron_q ephemeron_broken_q ephemeron_key ephemeron_datum reference_barrier)))
