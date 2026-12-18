"""Reload Scheme programs with live libraries, cached code and host callbacks."""

import gc
import os
import sys
import unittest
import weakref
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

import ocotillo


ENGINE = """
(define-library (engine)
  (export tick! ticks)
  (import (scheme base))
  (begin
    (define ticks 0)
    (define (tick!) (set! ticks (+ ticks 1)) ticks)))
"""

VIEW = """
(define-library (view)
  (export render)
  (import (scheme base) (style) (engine))
  (begin (define (render) (format-count (tick!)))))
"""

STYLE = """
(define-library (style)
  (export format-count)
  (import (scheme base))
  (include "format.scm"))
"""

MAIN = """(import (scheme base) (engine) (view))
(include "title.scm")
(define obsolete 10)
(define (panel) (string-append title (number->string (render))))
"""


class ReloadTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.main = self.root / "panel.scm"
        self.main.write_text(MAIN)
        self.title = self.root / "title.scm"
        self.title.write_text('(define title "v1:")')
        self.engine = self.root / "engine.sld"
        self.engine.write_text(ENGINE)
        self.view = self.root / "view.sld"
        self.view.write_text(VIEW)
        self.style = self.root / "style.sld"
        self.style.write_text(STYLE)
        self.format = self.root / "format.scm"
        self.macro(1)
        self.enterContext(patch.dict(os.environ, OCOTILLO_BUILD_DIR=str(self.root / "cache")))

    def macro(self, factor):
        self.format.write_text(
            f"(define-syntax format-count (syntax-rules () ((_ x) (* {factor} x))))"
        )

    def test_transitive_macro_and_cached_dependencies(self):
        previous = sys.modules.get("engine")
        a, b = ocotillo.load(self.main), ocotillo.load(self.main)
        expected = {self.main, self.title, self.view, self.engine, self.format, self.style}
        for app in (a, b):
            self.assertEqual(set(app.dependencies()), expected)
            self.assertFalse(app.reload())
        engine, render, panel = a["tick!"], a["render"], a["panel"]
        self.assertEqual(panel(), "v1:1")
        self.macro(3)
        self.assertTrue(a.reload())
        self.assertIs(a["tick!"], engine)
        self.assertIsNot(a["render"], render)
        self.assertEqual(a["panel"](), "v1:6")
        self.assertEqual(panel(), "v1:3")
        self.assertEqual(b["panel"](), "v1:1")
        self.assertTrue(b.reload())
        self.assertEqual(b["panel"](), "v1:6")
        self.assertFalse(a.reload())
        self.assertIs(sys.modules.get("engine"), previous)

    def test_replay_loaded_sources_and_injected_bindings_only(self):
        app = ocotillo.Session()
        events = []
        app["notify!"] = events.append
        app.load(self.main)
        app.load(source="(notify! title) (define host notify!)", filename=self.root / "virtual.scm")
        app.eval('(notify! "interactive") (define temporary 1)')
        self.assertFalse(app.reload())
        self.assertEqual(events, ["v1:", "interactive"])
        render = app["render"]
        self.title.write_text('(define title "v2:")')
        self.assertTrue(app.reload())
        self.assertIs(app["render"], render)
        self.assertIs(app["host"], app["notify!"])
        self.assertEqual(events, ["v1:", "interactive", "v2:"])
        self.assertNotIn(self.root / "virtual.scm", app.dependencies())
        with self.assertRaises(KeyError):
            app["temporary"]
        self.assertTrue(app.reload(force=True))
        self.assertEqual(events[-2:], ["v2:", "v2:"])

    def test_failure_then_retry_and_validate_before_commit(self):
        app = ocotillo.load(self.main)
        panel = app["panel"]
        files = app.dependencies()
        self.macro(2)
        self.view.write_text(VIEW.replace("(tick!)", "(if)"))
        with self.assertRaises(SyntaxError):
            app.reload()
        self.assertIs(app["panel"], panel)
        self.assertEqual(app.dependencies(), files)
        self.assertEqual(panel(), "v1:1")
        self.view.write_text(VIEW)
        self.main.write_text(MAIN + '\n(error "broken")')
        with self.assertRaisesRegex(Exception, "broken"):
            app.reload()
        self.assertIs(app["panel"], panel)
        self.main.write_text(MAIN.replace("(define obsolete 10)", ""))

        def reject(candidate):
            self.assertIsNot(candidate["panel"], panel)
            self.assertIs(app["panel"], panel)
            raise ValueError("rejected")

        with self.assertRaisesRegex(ValueError, "rejected"):
            app.reload(validate=reject)
        self.assertIs(app["panel"], panel)
        self.assertTrue(app.reload())
        self.assertEqual(app["panel"](), "v1:4")
        with self.assertRaises(KeyError):
            app["obsolete"]

    def test_graph_changes_and_old_generation_collection(self):
        app = ocotillo.load(self.main)
        old = weakref.ref(app["render"])
        self.style.unlink()
        with self.assertRaises(ImportError):
            app.reload()
        self.assertEqual(app["panel"](), "v1:1")
        self.main.write_text("(import (scheme base) (engine)) (define (panel) (tick!))")
        self.assertTrue(app.reload())
        self.assertEqual(set(app.dependencies()), {self.main, self.engine})
        self.assertEqual(app["panel"](), 2)
        gc.collect()
        self.assertIsNone(old())
        self.style.write_text(STYLE)
        self.main.write_text(MAIN)
        self.assertTrue(app.reload())
        self.assertEqual(app["panel"](), "v1:3")

    def test_inline_root_and_delayed_environment(self):
        app = ocotillo.load(source="""
            (import (scheme base) (engine) (scheme eval))
            (define (later) (eval '(tick!) (environment '(engine))))
        """, filename=self.main)
        self.assertEqual(set(app.dependencies()), {self.engine})
        self.assertEqual(app["later"](), 1)
        self.engine.write_text(ENGINE.replace("ticks 0", "ticks 40"))
        self.assertTrue(app.reload())
        self.assertEqual(app["later"](), 41)
        self.assertEqual(app["ticks"], 41)

    def test_reject_restores_assignments_in_reused_libraries(self):
        app = ocotillo.load(self.main)
        self.assertEqual(app["panel"](), "v1:1")
        self.main.write_text(MAIN + '\n(tick!) (error "abort")')
        with self.assertRaisesRegex(Exception, "abort"):
            app.reload()
        self.assertEqual(app["ticks"], 1)
        self.assertEqual(app["panel"](), "v1:2")
        self.main.write_text(MAIN)
        self.assertFalse(app.reload())

    def test_new_preferred_source_and_cond_expand(self):
        preferred = self.root / "preferred"
        preferred.mkdir()
        app = ocotillo.load(self.main, library_path=[preferred])
        alternate = preferred / "engine.sld"
        alternate.write_text(ENGINE.replace("ticks 0", "ticks 20"))
        self.assertTrue(app.reload())
        self.assertEqual(app["panel"](), "v1:21")
        self.assertNotIn(self.engine, app.dependencies())
        self.assertIn(alternate, app.dependencies())
        self.assertFalse(app.reload())
        self.view.write_text("""
            (define-library (view)
              (export render)
              (import (scheme base))
              (cond-expand
                ((library (optional)) (begin (define (render) 23)))
                (else (begin (define (render) 24)))))
        """)
        self.assertTrue(app.reload())
        self.assertEqual(app["render"](), 24)
        (preferred / "optional.sld").write_text("(define-library (optional) (export))")
        self.assertTrue(app.reload())
        self.assertEqual(app["render"](), 23)
        self.assertFalse(app.reload())

    def test_assignments_replay_in_order_and_eval_is_transient(self):
        session = ocotillo.Session()
        self.assertFalse(session.reload())
        session["input"] = 10
        session.load(source="(define first input)")
        session["input"] = 20
        session.load(source="(define second input)")
        session["input"] = 30
        self.assertTrue(session.reload(force=True))
        self.assertEqual((session["first"], session["second"], session["input"]), (10, 20, 30))

    def test_failing_initializer_runs_once_during_cache_validation(self):
        app = ocotillo.load(self.main)
        events = []
        hook = ModuleType("reload_hook")
        hook.notify = events.append
        self.style.write_text(STYLE.replace(
            '(include "format.scm")',
            '(import (only reload-hook notify)) (begin (notify 1) (error "failed")) '
            '(include "format.scm")',
        ))
        with patch.dict(sys.modules, reload_hook=hook):
            with self.assertRaisesRegex(Exception, "failed"):
                app.reload()
        self.assertEqual(events, [1])
        self.assertEqual(app["panel"](), "v1:1")

    def test_published_variables_keep_their_importing_revision(self):
        self.engine.write_text("""
            (define-library (engine)
              (export state set-state!)
              (import (scheme base))
              (begin (define state 0)
                     (define-syntax set-state!
                       (syntax-rules () ((_ n) (set! state n))))))
        """)
        self.main.write_text("""
            (import (scheme base) (engine))
            (define (read) state)
            (define (write x) (set-state! x))
        """)
        session = ocotillo.load(self.main)
        old = session["read"]
        self.engine.write_text(self.engine.read_text() + "\n;; new revision")
        self.assertTrue(session.reload())
        session["write"](7)
        self.assertEqual(session["read"](), 7)
        self.assertEqual(old(), 0)

    def test_nested_reload_cannot_commit_over_another_revision(self):
        app = ocotillo.load(self.main)
        self.title.write_text('(define title "changed:")')
        with self.assertRaisesRegex(RuntimeError, "nest"):
            app.reload(validate=lambda candidate: candidate.reload(force=True))
        self.assertEqual(app["title"], "v1:")
        self.assertTrue(app.reload())
        self.assertEqual(app["title"], "changed:")
