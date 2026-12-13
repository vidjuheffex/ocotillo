(import (scheme base) (scheme show) (srfi 64))
(test-begin "Tangerine legacy formatting contracts")
;; State names are symbols, so these need no bindings and remain
;; accessible even when a lexical variable of the same name shadows one.
(test-equal "2:5:2"
 (show #f (with! (custom 2))
          (fn (custom) (each custom ":"))
          (with ((custom 5)) (fn ((x custom)) (each x ":")))
          (fn (custom) custom)))
(test-equal "a1" (let ((col 'unrelated)) (show #f "a" (fn (col) col))))
(test-equal "4" (show #f (fn ((col)) (each (+ col 4)))))
(test-equal "3.9Ki" (show #f (numeric/si 3986)))
(test-equal "0.00" (show #f (with ((precision 2)) 1e-17)))
(test-equal "1,234.50" (show #f (numeric/comma 1234.5 10 2)))
(test-equal 6 (unicode-terminal-width "日本語"))
(test-equal "語" (show #f (as-unicode (trimmed 2 "日本語"))))
(test-equal "\x1b;[31mred\x1b;[0m" (show #f (as-red "red")))
(test-equal "(foo bar)\n" (show #f (pretty '(foo bar))))
(test-end "Tangerine legacy formatting contracts")
