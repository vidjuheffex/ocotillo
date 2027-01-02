"""Characterize ordinary applications under the two existing revision APIs."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo.embedding import Session
from ocotillo.lang.read import IncompleteInput
from ocotillo.runtime.control_runtime import SchemeError


def counter(step, initial=0):
    """Build the application library for one edit."""
    return f"""
    (define-library (counter)
      (import (scheme base) (srfi 69) (only builtins dict))
      (export count bump! label make-ticker box items table resource touch! read-x)
      (begin
        (define count {initial})
        (define (bump!) (set! count (+ count {step})) count)
        (define (label) {step})
        (define (make-ticker)
          (let ((n 0)) (lambda () (set! n (+ n {step})) n)))
        (define-record-type <cell> (cell x) cell? (x read-x write-x!))
        (define box (cell 0))
        (define items (vector 0))
        (define table (make-hash-table))
        (define resource (dict))
        (define (touch!)
          (write-x! box 7)
          (vector-set! items 0 7)
          (hash-table-set! table 'key 7))))
    """


PROGRAM = """
(import (scheme base) (counter))
(define-record-type <listener> (listener callback) listener? (callback handler))
(define saved label)
(define callbacks (list label))
(define slots (vector label))
(define button (listener label))
(define captured (let ((f label)) (lambda () (f))))
(define ticker (make-ticker))
(register! label)
"""


class RevisionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "counter.sld"
        self.source.write_text(counter(1))
        self.events = []
        self.app = Session(library_path=[self.root])
        self.app["register!"] = self.events.append
        self.app.load(source=PROGRAM)

    def replace(self, source):
        """Apply a library edit from the host, outside the application."""
        self.source.write_text(source)
        self.app.eval("(reload-library! '(counter))")

    def test_in_place(self):
        app = self.app
        app.eval("(import (ocotillo reload) (srfi 64))")
        self.assertEqual(app.eval("(begin (bump!) (bump!) (bump!))"), 3)
        self.assertEqual(app["ticker"](), 1)
        previous = {key: app[key] for key in ("box", "items", "table", "resource")}
        app["touch!"]()
        previous["resource"]["key"] = 7
        self.assertEqual(app.eval("(read-x box)"), 7)
        self.replace(counter(2))
        app.eval("""
          (test-begin "in-place revision baseline")
          (test-equal 2 (label))
          (test-equal 1 (saved))
          (test-equal 1 ((car callbacks)))
          (test-equal 1 ((vector-ref slots 0)))
          (test-equal 1 ((handler button)))
          (test-equal 1 (captured))
          (test-equal 2 (ticker))
          (test-equal 0 (read-x box))
          (test-equal 0 (vector-ref items 0))
          (test-equal 0 count)
          (test-equal 2 (bump!))
          (define failures (test-runner-fail-count (test-runner-current)))
          (test-end "in-place revision baseline")
        """)
        self.assertEqual(app["failures"], 0)
        self.assertEqual([callback() for callback in self.events], [1])
        for key, value in previous.items():
            self.assertIsNot(app[key], value, key)
        self.replace(counter(3, 10))
        self.assertEqual(app["bump!"](), 13)

    def test_entry_include(self):
        part = self.root / "body.scm"
        part.write_text("(define (render) 1)")
        main = self.root / "main.scm"
        main.write_text('(import (scheme base)) (include "body.scm") (register! render)')
        app = Session(library_path=[self.root])
        handlers = []
        app["register!"] = handlers.append
        app.load(main)
        self.assertIn(part.resolve(), app.dependencies())
        part.write_text("(define (render) 2)")
        self.assertTrue(app.reload())
        self.assertEqual([callback() for callback in handlers], [1, 2])

    def test_failed_edits_and_recovery(self):
        bad_macro = "(let-syntax ((m (syntax-rules () ((_ x) x)))) (m))"
        for bad, error in (
            ("(", IncompleteInput),
            (counter(2, "(if)"), SyntaxError),
            (counter(2, bad_macro), SyntaxError),
            ("(define-library (counter) (import (missing app)))", ModuleNotFoundError),
            (counter(2, '(error "bad init")'), SchemeError),
        ):
            with self.subTest(source=bad):
                self.source.write_text(bad)
                with self.assertRaises(error):
                    self.app.reload()
                self.assertEqual(self.app["label"](), 1)
                self.assertEqual(self.events[0](), 1)
        self.source.write_text(counter(2))
        self.assertTrue(self.app.reload())
        self.assertEqual(self.app["label"](), 2)
        self.assertEqual([callback() for callback in self.events], [1, 2])

    def test_transformed_reexport(self):
        (self.root / "facade.sld").write_text("""
          (define-library (facade)
            (import (rename (only (counter) label) (label title)))
            (export title))
        """)
        (self.root / "screen.sld").write_text("""
          (define-library (screen)
            (import (scheme base) (prefix (facade) ui:))
            (export draw)
            (begin (define (draw) (ui:title))))
        """)
        (self.root / "stable.sld").write_text("""
          (define-library (stable)
            (import (scheme base)) (export unrelated)
            (begin (define (unrelated) 0)))
        """)
        app = Session(library_path=[self.root])
        app.load(source="(import (screen) (stable))")
        unrelated = app["unrelated"]
        self.assertEqual(app["draw"](), 1)
        self.source.write_text(counter(2))
        self.assertTrue(app.reload())
        self.assertEqual(app["draw"](), 2)
        self.assertIs(app["unrelated"], unrelated)

    def test_interface_replay(self):
        app = Session(library_path=[self.root])
        app.load(source="(import (only (counter) label)) (define (draw) (label))")
        old = app["draw"]
        self.source.write_text(counter(2).replace("label", "title"))
        with self.assertRaisesRegex(SyntaxError, "label"):
            app.reload()
        self.assertEqual(app["draw"](), 1)
        self.source.write_text(counter(3).replace("(label)", "(label x)"))
        # Successful publication alone cannot establish call compatibility.
        self.assertTrue(app.reload())
        with self.assertRaises(TypeError):
            app["draw"]()
        self.assertEqual(old(), 1)

    def test_host_owned_dispatch(self):
        """Try a framework adapter for a known entry point using only public APIs."""
        app = Session(library_path=[self.root])
        app.load(source="(import (counter))")
        handlers = [lambda: app["label"]()]

        def validate(candidate):
            # This particular query is pure and safe to call before publication.
            candidate["label"]()

        self.source.write_text(counter(2).replace("(label)", "(label x)"))
        with self.assertRaises(TypeError):
            app.reload(validate=validate)
        self.assertEqual(handlers[0](), 1)
        self.source.write_text(counter(3))
        self.assertTrue(app.reload(validate=validate))
        self.assertEqual(handlers[0](), 3)
