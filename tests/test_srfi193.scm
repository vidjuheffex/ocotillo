(import (scheme base) (srfi 64) (srfi 193))
(test-group "Command line"
  (test-equal (cdr (command-line)) (command-args))
  (if (script-file)
      (test-equal (script-file) (string-append (script-directory) (command-name)))
      (begin
        (test-equal '("") (command-line))
        (test-eqv #f (command-name))
        (test-eqv #f (script-directory)))))
