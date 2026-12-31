;;> Reload a project library from its file or a complete declaration string.
;;> Retained procedures keep their captured cells. Group synchronous edits
;;> in a transaction and register cleanup or publication thunks with the
;;> rollback and commit hooks. Hooks run in reverse registration order.
(define-library (ocotillo reload)
  (export reload-library! reload-library-from-string! call-with-reload-transaction
          reload-on-commit! reload-on-rollback!)
  (import (rename (only ocotillo.runtime.reload
                        reload-library reload-library-from-string call-with-reload-transaction
                        reload-on-commit reload-on-rollback)
                  (reload-library reload-library!)
                  (reload-library-from-string reload-library-from-string!)
                  (reload-on-commit reload-on-commit!)
                  (reload-on-rollback reload-on-rollback!))))
