;;> The alias definition shares a lexical binding rather than copying its
;;> current value, including macro and auxiliary syntax bindings. It is
;;> expander syntax, since an ordinary R7RS library cannot transfer bindings.
;;> Within a syntax-case clause, an alias can refer to a pattern variable
;;> in a syntax template, preserving its original ellipsis depth.
(define-library (srfi 212)
  (export alias)
  (import (only ocotillo.lang.core alias)))
