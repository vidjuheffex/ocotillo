;;> The alias definition shares a lexical binding rather than copying its
;;> current value, including macro and auxiliary syntax bindings. It is
;;> expander syntax, since an ordinary R7RS library cannot transfer bindings.
;;> The current expander does not implement syntax-case; aliases of its
;;> pattern-variable bindings cannot yet be exercised.
(define-library (srfi 212)
  (export alias)
  (import (only ocotillo.lang.core alias)))
