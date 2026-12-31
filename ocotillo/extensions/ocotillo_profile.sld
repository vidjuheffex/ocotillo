;;> On desktop Python, run a synchronous thunk and write its timing report
;;> to standard error. Return all its values and propagate exceptions.
(define-library (ocotillo profile)
  (export with-profile)
  (import (only ocotillo.runtime.profile with-profile enable-profile-locations))
  (begin (enable-profile-locations)))
