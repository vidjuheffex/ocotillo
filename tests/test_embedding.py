"""Python embedding, including separate live instances of cached libraries."""

import gc
import json
import os
import subprocess
import sys
import unittest
import weakref
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import ocotillo
from ocotillo import libraries


COUNTER = """
(define-library (counter)
  (export increment! total clear! make-item item?)
  (import (scheme base))
  (begin
    (define total 0)
    (define (increment!) (set! total (+ total 1)) total)
    (define-syntax clear! (syntax-rules () ((_) (set! total 0))))
    (define-record-type item (make-item) item?)))
"""


class EmbeddingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.source = self.root / "panel.scm"
        self.source.write_text("(import (scheme base) (counter))")
        (self.root / "counter.sld").write_text(COUNTER)
        settings = patch.dict(os.environ, OCOTILLO_BUILD_DIR=str(self.root / "cache"))
        settings.start()
        self.addCleanup(settings.stop)

    def test_source_and_interaction(self):
        self.assertEqual(ocotillo.eval("(+ 10 20)"), 30)
        self.assertIsNone(ocotillo.eval("(define standalone 1)"))
        with self.assertRaises(NameError):
            ocotillo.eval("standalone")
        scheme = ocotillo.load(source="""
            (import (scheme base))
            (define (make-panel obj callback) (callback obj) obj)
            (define connected? #t)
            (define x 1)
        """)
        events, host = [], object()
        self.assertIs(scheme["make-panel"](host, events.append), host)
        self.assertIs(events[0], host)
        self.assertIs(scheme["connected?"], True)
        self.assertEqual(scheme.eval("(set! x 3) (* x x)"), 9)
        self.assertIsNone(scheme.eval("x (define y 5)"))
        self.assertIsNone(scheme.eval(""))
        self.assertEqual(scheme.eval("(begin (+ 1 1) (+ x y))"), 8)
        self.assertEqual(scheme.eval("(values 1 2)").items, (1, 2))
        with self.assertRaises(KeyError):
            scheme["make__panel"]
        with self.assertRaises(KeyError):
            scheme["define"]
        with self.assertRaises(KeyError):
            scheme["+"] = 0

    def test_program_imports_and_arguments(self):
        with self.assertRaises(NameError):
            ocotillo.load(source="(+ 1 2)")
        with self.assertRaises(TypeError):
            ocotillo.load()
        with self.assertRaises(TypeError):
            ocotillo.load(self.source, source="3")
        with self.assertRaises(TypeError):
            ocotillo.load(self.source, filename="other.scm")
        with self.assertRaises(FileNotFoundError):
            ocotillo.load(self.root / "missing.scm")
        (self.root / "value.scm").write_text("(define answer 42)")
        session = ocotillo.load(
            source='(import (scheme base)) (include "value.scm")', filename=self.source,
        )
        self.assertEqual(session["answer"], 42)
        self.assertIsNone(session.eval("(set! answer 1)"))

    def test_injection_and_incremental_load(self):
        session = ocotillo.Session()
        session["host-object"] = obj = object()
        session["notify!"] = lambda value: value
        session.eval("(define (get) (notify! host-object))")
        self.assertIs(session["get"](), obj)
        session["host-object"] = new = object()
        self.assertIs(session.eval("(get)"), new)
        session.load(self.source)
        self.assertEqual(session["increment!"](), 1)
        extra = self.root / "extra.scm"
        extra.write_text("(import (counter)) (define after (increment!))")
        session.load(str(extra))
        self.assertEqual(session["after"], 2)
        self.assertEqual(session["total"], 2)

    def test_cached_instances(self):
        a = ocotillo.load(self.source)
        self.assertEqual(a["increment!"](), 1)
        self.assertEqual(a["increment!"](), 2)
        with patch.object(libraries, "_compile", side_effect=AssertionError("cache miss")):
            b = ocotillo.load(str(self.source))
        self.assertEqual(b["increment!"](), 1)
        self.assertEqual(a["total"], 2)
        self.assertEqual(b["total"], 1)
        self.assertFalse(b["item?"](a["make-item"]()))
        self.assertTrue(a["item?"](a["make-item"]()))
        a.eval("(clear!)")
        self.assertEqual(a["total"], 0)
        self.assertEqual(b["total"], 1)
        with self.assertRaises(KeyError):
            a["total"] = 7

    def test_resolution_and_late_callbacks(self):
        (self.root / "pyproject.toml").write_text('[tool.ocotillo]\nlibrary-path = ["src"]')
        common = self.root / "src"
        common.mkdir()
        (common / "view.sld").write_text("""
            (define-library (view)
              (export which)
              (import (scheme base) (choice))
              (begin (define (which) (chosen))))
        """)
        sessions = []
        for mode in ("production", "development", "production"):
            path = self.root / mode
            path.mkdir(exist_ok=True)
            (path / "choice.sld").write_text(f"""
                (define-library (choice)
                  (export chosen) (import (scheme base))
                  (begin (define-syntax chosen (syntax-rules () ((_) "{mode}")))))
            """)
            sessions.append(ocotillo.load(source="""
                (import (scheme base) (view) (scheme eval))
                (define (later)
                  (eval '(chosen) (environment '(scheme base) '(choice))))
            """, filename=self.source, library_path=[path]))
        for session, mode in zip(sessions, ("production", "development", "production")):
            self.assertEqual(session["which"](), mode)
            self.assertEqual(session["later"](), mode)
            self.assertEqual(session.eval("(cond-expand ((library (choice)) 'yes) (else 'no))"), "yes")

    def test_editable_provider(self):
        site = self.root / "site"
        provider = self.root / "editable package"
        metadata = site / "sample-1.dist-info"
        metadata.mkdir(parents=True)
        (metadata / "entry_points.txt").write_text(
            "[ocotillo.library_sources]\nsample = sample.scheme\n"
        )
        (metadata / "direct_url.json").write_text(json.dumps({
            "url": provider.as_uri(), "dir_info": {"editable": True},
        }))
        package = provider / "src" / "sample"
        scheme = package / "scheme"
        scheme.mkdir(parents=True)
        (package / "__init__.py").write_text("raise AssertionError('imported provider')")
        (scheme / "tally.sld").write_text(COUNTER.replace("(counter)", "(tally)"))
        with patch.object(sys, "path", [str(site), str(provider / "src"), *sys.path]):
            session = ocotillo.load(source="(import (tally))")
            self.assertEqual(session["increment!"](), 1)
            self.assertIn(scheme, libraries.source_settings().package_path)

    def test_host_limits_from_cold_start(self):
        subprocess.run([sys.executable, "-c", """
import os, sys
sys.set_int_max_str_digits(640)
before = sys.getrecursionlimit(), dict(os.environ)
import ocotillo
scheme = ocotillo.Session()
digits = "1" * 800
assert str(scheme.eval("(number->string " + digits + ")")) == digits
assert sys.get_int_max_str_digits() == 640
assert before == (sys.getrecursionlimit(), dict(os.environ))
assert ocotillo.libraries._settings is None
"""], check=True)

    def test_reexport_and_publication(self):
        # State is assigned by an importing macro, so the emitted assignment
        # has to publish a change to copied bindings in this registry alone.
        (self.root / "state.sld").write_text("""
            (define-library (state)
              (export state update!)
              (import (scheme base))
              (begin (define state 0)
                     (define-syntax update! (syntax-rules () ((_ x) (set! state x))))))
        """)
        (self.root / "api.sld").write_text("""
            (define-library (api)
              (export (rename state visible) update!)
              (import (state)))
        """)
        self.source.write_text("(import (scheme base) (api) (prefix (state) s:))")
        a, b = ocotillo.load(self.source), ocotillo.load(self.source)
        a.eval("(update! 4)")
        self.assertEqual((a["visible"], a["s:state"]), (4, 4))
        self.assertEqual((b["visible"], b["s:state"]), (0, 0))
        b.eval("(update! 7)")
        self.assertEqual((a["visible"], b["visible"]), (4, 7))

    def test_host_and_errors(self):
        def snapshot():
            return (sys.modules["__main__"], sys.argv[:], sys.path[:], Path.cwd(),
                    dict(os.environ), libraries._settings, libraries.located(),
                    sys.modules.get("counter"))

        before = snapshot()
        session = ocotillo.load(self.source)
        with self.assertRaises(SyntaxError) as error:
            session.eval("\n(if)", filename="problem.scm")
        self.assertEqual(error.exception.filename, "problem.scm")
        self.assertEqual(error.exception.lineno, 2)
        with self.assertRaisesRegex(ValueError, "callback failed"):
            def fail():
                raise ValueError("callback failed")

            session["fail!"] = fail
            session.eval("(fail!)")
        with self.assertRaises(ModuleNotFoundError):
            session.eval("(import missing-python-module)")
        with self.assertRaises(ModuleNotFoundError):
            session.eval("(import (missing-scheme-library))")
        self.assertEqual(snapshot(), before)

    def test_lifetime(self):
        session = ocotillo.load(self.source)
        callback = session["increment!"]
        ref = weakref.ref(callback)
        del session
        gc.collect()
        self.assertEqual(callback(), 1)
        del callback
        gc.collect()
        self.assertIsNone(ref())
