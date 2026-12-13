(define-library (srfi 159 unicode)
  (export as-unicode unicode-terminal-width)
  (import (rename (only (srfi 166 unicode) terminal-aware string-terminal-width)
                  (terminal-aware as-unicode) (string-terminal-width unicode-terminal-width))))
