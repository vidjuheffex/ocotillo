; SPDX-FileCopyrightText: 2026 Sergei Egorov
;
; SPDX-License-Identifier: MIT

(import (scheme base) (scheme read) (scheme write))
(import (srfi 272))

(import (srfi 64)
        (prefix (srfi 272 basic) basic:)
        (prefix (srfi 272 intermediate) intermediate:)
        (prefix (srfi 272 advanced) advanced:)
        (prefix (srfi 272 fancy) fancy:)
        (prefix (srfi 272 measure) measure:)
        (prefix (srfi 272 colorize) colorize:)
        (prefix (srfi 272 show) show:)
)
(define (pp-test input expected)
  (let ((p (open-output-string)))
    (pp (read (open-input-string input)) p)
    (test-equal expected (get-output-string p))))
(test-begin "Pretty printing")
(pp-test "1" "1\n")
(pp-test "'(a b)" "'(a b)\n")
(pp-test "'(a . b)" "'(a . b)\n")
(pp-test "`(,a ,@b)" "`(,a ,@b)\n")
(pp-test
  "(let ((x 1) (y 2) (zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz 3)) (display x) (display y))"
  "(let\n ((x 1) (y 2) (zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz 3))\n (display x)\n (display y))\n")

(test-eq advanced:pp-width fancy:pp-width)
(parameterize ((advanced:pp-width 35))
  (advanced:pp-width 40)
  (test-equal 40 (advanced:pp-width))
  (test-error (advanced:pp-width -1)))
(test-equal 80 (advanced:pp-width))
(let ((out (open-output-string)))
  (advanced:pp '(1 2 3) out advanced:pp-width 40)
  (test-equal "(1 2 3)\n" (get-output-string out)))
(test-end "Pretty printing")
