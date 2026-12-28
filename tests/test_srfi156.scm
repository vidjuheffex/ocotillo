(import (scheme base) (srfi 64) (srfi 156))
(test-group "SRFI 156"
  (test-assert ((is 0 < _ < 3) 2))
  (test-assert ((isnt _ = _) 2 3)))
