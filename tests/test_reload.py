"""Retained closures and transactional Scheme library replacement."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo.embedding import Session
from ocotillo.runtime.cooperative import Machine
from ocotillo.runtime.reload import runtime_bindings


class Reload(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "state.sld").write_text("""
          (define-library (state) (export previous save!) (import (scheme base))
            (begin (define previous #f) (define (save! f) (set! previous f))))
        """)
        self.write(1)
        (self.root / "other.sld").write_text("""
          (define-library (other) (export x) (import (scheme base)) (begin (define x 1)))
        """)
        self.session = Session(library_path=[self.root])
        self.run_scheme = self.session.eval
        self.run_scheme("""
          (import (demo) (state) (other) (ocotillo reload) (srfi 64))
          (define saved (make-counter 0)) (save! saved)
        """)

    def write(self, version, init="0"):
        extra = "gone obsolete" if version == 1 else ""
        body = """(define gone 42)
                  (define-syntax obsolete (syntax-rules () ((_) 42)))""" if extra else ""
        (self.root / "demo.sld").write_text(f"""
          (define-library (demo)
            (import (scheme base) (state) (srfi 290))
            (export paused make-counter snapshot revision {extra})
            (begin
              {body}
              (define (step n) (+ n {version}))
              (define (paused job) (let ((n (await job))) (+ 0 (step n))))
              (define snapshot {init})
              (define-syntax revision (syntax-rules () ((_) {version})))
              (define (make-counter n)
                (lambda () (set! n (+ n 1)) (+ 0 (step n))))))
        """)

    def test_retained(self):
        saved = self.session["saved"]
        self.assertEqual(Machine(saved).advance().value, 2)
        module = self.session._registry.modules["demo"]
        self.assertTrue(any(k.startswith("_Z_guard_") for k in runtime_bindings(module)))
        self.write(10, "(previous)")
        self.run_scheme("(reload-library! '(demo))")
        self.assertEqual(Machine(saved).advance().value, 13)
        self.assertEqual(self.run_scheme("(revision)"), 10)
        self.assertNotIn("gone", vars(module))
        self.assertNotIn("obsolete", vars(module._macro_))
        self.assertNotIn("obsolete", self.session._compiler.module.macros)
        with self.assertRaises(KeyError):
            self.session["gone"]
        self.run_scheme("""
          (test-begin "reload")
          (test-equal 12 snapshot)
          (test-equal 14 (saved))
          (test-equal 10 (revision))
          (define failures (test-runner-fail-count (test-runner-current)))
          (test-end "reload")
        """)
        self.assertEqual(self.session["failures"], 0)

    def test_rollback(self):
        registry = self.session._registry
        records = registry.records.copy()
        keys = registry.keys.copy()
        self.write(10)
        (self.root / "other.sld").write_text("""
          (define-library (other) (export x) (import (scheme base))
            (begin (define x (error "bad revision"))))
        """)
        with self.assertRaisesRegex(Exception, "bad revision"):
            self.run_scheme("""
              (call-with-reload-transaction
                (lambda () (reload-library! '(demo)) (reload-library! '(other))))
            """)
        self.assertEqual(registry.records, records)
        self.assertEqual(registry.keys, keys)
        self.assertEqual(self.run_scheme("(revision)"), 1)
        self.assertEqual(self.run_scheme("(obsolete)"), 42)
        self.assertEqual(self.run_scheme("(saved)"), 2)
        self.assertEqual(self.session["gone"], 42)
        self.assertEqual(self.session["x"], 1)

    def test_cached_direct_library(self):
        for _ in range(2):
            session = Session(library_path=[self.root], persistent=False)
            session.eval("(import (demo) (state) (ocotillo reload)) (define f (make-counter 3))")
        self.write(4)
        session.eval("(reload-library! '(demo))")
        self.assertEqual(session.eval("(f)"), 8)

    def test_diagnostics(self):
        from ocotillo.runtime.reload import missing_bindings

        saved = self.session["saved"]
        Machine(saved).advance()
        self.assertEqual(missing_bindings(saved), [])
        module = self.session._registry.modules["demo"]
        delattr(module, "_Z_guard_step")
        self.assertIn("_Z_guard_step", missing_bindings(saved))

    def test_commit(self):
        self.write(7)
        (self.root / "other.sld").write_text("""
          (define-library (other) (export x) (import (scheme base) (demo))
            (begin (define x (revision))))
        """)
        result = self.run_scheme("""
          (call-with-reload-transaction
            (lambda () (reload-library! '(demo)) (reload-library! '(other)) x))
        """)
        self.assertEqual(result, 7)
        self.assertEqual(self.session["x"], 7)

    def test_failed_export(self):
        (self.root / "demo.sld").write_text("""
          (define-library (demo) (import (scheme base)) (export gone))
        """)
        with self.assertRaisesRegex(NameError, "unbound identifier"):
            self.run_scheme("(reload-library! '(demo))")
        self.assertEqual(self.run_scheme("(saved)"), 2)

    def test_resume_across_reload(self):
        from ocotillo.runtime import cooperative
        from ocotillo.runtime.srfi18_runtime import make_mutex

        self.run_scheme("(import (only (ocotillo future core) make-pending-future))")
        state = cooperative._Outcome()
        job = self.session["make-pending-future"](
            False, make_mutex(), True, state.wait, state.callbacks.register
        )
        parked = Machine(self.session["paused"], job).advance()
        self.assertIsInstance(parked, cooperative.Parked)
        self.write(10)
        self.run_scheme("(reload-library! '(demo))")
        state.publish(lambda: 32)
        self.assertEqual(parked.resume().value, 42)

    def test_repeated_reload_and_local_shadow(self):
        self.run_scheme("(define gone 99)")
        for version in (10, 20, 30):
            self.write(version)
            self.run_scheme("(reload-library! '(demo))")
            self.assertEqual(self.run_scheme("(revision)"), version)
            self.assertEqual(self.run_scheme("((make-counter 0))"), version + 1)
            self.assertEqual(self.session["gone"], 99)

    def test_session_isolation(self):
        other = Session(library_path=[self.root])
        other.eval("(import (demo))")
        self.write(10)
        self.run_scheme("(reload-library! '(demo))")
        self.assertEqual(other.eval("(revision)"), 1)
        self.assertEqual(other.eval("((make-counter 0))"), 2)

    def test_first_cooperative_call_during_failed_revision(self):
        saved = self.session["saved"]
        self.write(10)
        self.session["run-saved"] = lambda: Machine(saved).advance().value
        with self.assertRaisesRegex(Exception, "abort"):
            self.run_scheme("""
              (call-with-reload-transaction
                (lambda ()
                  (reload-library! '(demo))
                  (run-saved)
                  (error "abort")))
            """)
        # Binding rollback leaves the increment to the captured cell intact.
        self.assertEqual(Machine(saved).advance().value, 3)

    def test_generated_helper_lifetime(self):
        import gc

        module = self.session._registry.modules["other"]
        self.run_scheme("(define (update text) (reload-library-from-string! '(other) text))")
        update = self.session["update"]

        def revision(index):
            update(f"""(define-library (other)
              (import (scheme base) (srfi 290)) (export x)
              (begin
                (define (step{index} arg) (cons 'item{index} arg))
                (define (x) (car (step{index} '())))))""")
            self.assertEqual(str(Machine(self.session["x"]).advance().value), f"item{index}")

        revision(0)
        baseline = len(runtime_bindings(module))
        for i in range(1, 201):
            revision(i)
            if i % 25 == 0:
                gc.collect()
        revision(201)
        revision(202)
        self.assertLessEqual(len(runtime_bindings(module)), baseline + 12)

    def test_source_and_hooks(self):
        events = []
        self.session["record"] = events.append
        self.session["text"] = """(define-library (other) (import (scheme base)) (export x)
                                    (begin (define x 22)))"""
        self.run_scheme("""
          (call-with-reload-transaction
            (lambda ()
              (reload-on-rollback! (lambda () (record -1)))
              (reload-on-commit! (lambda () (record x)))
              (reload-library-from-string! '(other) text)))
        """)
        self.assertEqual(events, [22])
        with self.assertRaisesRegex(Exception, "abort"):
            self.run_scheme("""
              (call-with-reload-transaction
                (lambda ()
                  (reload-on-commit! (lambda () (record -2)))
                  (reload-on-rollback! (lambda () (record x)))
                  (reload-on-rollback! (lambda () (record 42)))
                  (reload-library! '(other))
                  (error "abort")))
            """)
        self.assertEqual(events, [22, 42, 22])
        self.assertEqual(self.session["x"], 22)

    def test_collect_after_last_closure_and_suspended_frame(self):
        import gc
        from ocotillo.runtime import cooperative
        from ocotillo.runtime.srfi18_runtime import make_mutex

        self.run_scheme("(import (only (ocotillo future core) make-pending-future))")
        self.session["text"] = """(define-library (other)
          (import (scheme base) (srfi 290)) (export x)
          (begin (define (x job)
            (if job (begin (await job) 'suspended) (lambda () 'captured)))))"""
        self.run_scheme("(reload-library-from-string! '(other) text)")
        saved = self.session["x"](False)
        state = cooperative._Outcome()
        job = self.session["make-pending-future"](
            False, make_mutex(), True, state.wait, state.callbacks.register
        )
        parked = Machine(self.session["x"], job).advance()
        self.assertIsInstance(parked, cooperative.Parked)
        module = self.session._registry.modules["other"]
        for _ in range(4):
            gc.collect()
            self.run_scheme("(reload-library! '(other))")
        self.assertEqual(str(saved()), "captured")
        state.publish(lambda: 1)
        self.assertEqual(str(parked.resume().value), "suspended")
        del saved, parked
        gc.collect()
        self.run_scheme("(reload-library! '(other))")
        self.assertNotIn("_Z_symbol_captured", vars(module))
        self.assertNotIn("_Z_symbol_suspended", vars(module))

    def test_initializer_rollback_hook(self):
        self.session["text"] = """(define-library (demo)
          (import (scheme base) (state) (ocotillo reload)) (export snapshot)
          (begin
            (reload-on-rollback! (lambda () (save! 'cleaned)))
            (define snapshot (error "initialization failed"))))"""
        with self.assertRaisesRegex(Exception, "initialization failed"):
            self.run_scheme("(reload-library-from-string! '(demo) text)")
        self.assertEqual(str(self.session["previous"]), "cleaned")
        self.assertNotIn("_Z_symbol_cleaned", vars(self.session._registry.modules["demo"]))

    def test_hook_error_after_publication(self):
        events = []
        self.session["record"] = events.append
        self.write(10)
        with self.assertRaisesRegex(Exception, "hook failed"):
            self.run_scheme("""
              (call-with-reload-transaction
                (lambda ()
                  (reload-on-commit! (lambda () (record 1)))
                  (reload-on-commit! (lambda () (error "hook failed")))
                  (reload-on-rollback! (lambda () (record 2)))
                  (reload-library! '(demo))))
            """)
        self.assertEqual(events, [1])
        self.assertEqual(self.run_scheme("(revision)"), 10)
        with self.assertRaisesRegex(RuntimeError, "active transaction"):
            self.run_scheme("(reload-on-commit! (lambda () #t))")
