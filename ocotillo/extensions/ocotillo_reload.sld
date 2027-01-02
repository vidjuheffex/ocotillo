;;> Reload a project library from its file or a complete declaration string.
;;> For body-only edits, call prepare-procedures! after loading and before
;;> editing. Then revise-procedures! returns changed names while preserving
;;> other bindings. Unsupported edits raise a condition with the reason,
;;> source path, binding and line in its irritants.
;;> Retained procedures keep their captured cells. Group synchronous edits
;;> in a transaction and register cleanup or publication thunks with the
;;> rollback and commit hooks. Hooks run in reverse registration order.
(define-library (ocotillo reload)
  (export prepare-procedures! revise-procedures!
          reload-library! reload-library-from-string! call-with-reload-transaction
          reload-on-commit! reload-on-rollback!)
  (import (rename (only ocotillo.runtime.reload
                        prepare-procedures revise-procedures
                        reload-library reload-library-from-string call-with-reload-transaction
                        reload-on-commit reload-on-rollback)
                  (prepare-procedures prepare-procedures!)
                  (revise-procedures revise-procedures!)
                  (reload-library reload-library!)
                  (reload-library-from-string reload-library-from-string!)
                  (reload-on-commit reload-on-commit!)
                  (reload-on-rollback reload-on-rollback!))))
