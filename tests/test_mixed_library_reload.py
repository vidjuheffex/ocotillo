"""Characterize mixed revisions, including undesirable successful outcomes."""

import os
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks.mixed_revisions import SLOT, source, storage
from ocotillo.embedding import Session
from ocotillo.lang.read import IncompleteInput
from ocotillo.runtime.control_runtime import SchemeError

RELOAD = "(reload-library! '(mixed))"
RECORD = "(define-record-type <gesture> (gesture x) gesture? (x left))"


class MixedReload(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "mixed.sld"
        self.session = Session(library_path=[self.root])
        self.run_scheme = self.session.eval

    def start(self, text, imports=""):
        self.path.write_text(text)
        self.session.load(source=f"(import (scheme base) (ocotillo reload) (mixed) {imports})")

    def replace(self, text, action=RELOAD):
        self.path.write_text(text)
        self.run_scheme(action)

    def test_procedure_only(self):
        self.start(source(1), "(srfi 64) (srfi 69)")
        self.run_scheme("""
          (define old-run run)
          (define old-app app)
          (define old-items items)
          (define old-cache cache)
          (define old-record (gesture 7))
          (define accepts? gesture?)
          (define captured (let ((g old-record)) (lambda () (gesture? g))))
          (tick!) (vector-set! items 0 7) (hash-table-set! cache 'key 7)
        """)
        self.replace(source(2))
        self.run_scheme("""
          (test-begin "mixed replacement")
          (test-equal 0 count)
          (test-equal 2 (run))
          (test-equal 1 (tick!))
          (test-equal 2 (old-run))
          (test-equal 3 (run))
          (test-equal 1 (vector-ref items 0))
          (test-equal 7 (vector-ref old-items 0))
          (test-equal 7 (hash-table-ref old-cache 'key))
          (test-equal 0 (hash-table-size cache))
          (test-assert (accepts? old-record))
          (test-assert (not (captured)))
          (define failures (test-runner-fail-count (test-runner-current)))
          (test-end "mixed replacement")
        """)
        self.assertEqual(self.session["failures"], 0)
        with self.assertRaises(TypeError):
            self.session["left"](self.session["old-record"])
        self.assertIsNot(self.run_scheme("app"), self.session["old-app"])

    def test_schemas(self):
        self.start(source(1))
        for ctor, fields in [
            ("gesture x", "(x left)"), ("new-gesture x", "(x left)"),
            ("gesture x y", "(x left) (y right)"), ("gesture", ""),
            ("gesture y", "(y left)"),
        ]:
            with self.subTest(ctor=ctor, fields=fields):
                old = self.session["gesture"](1)
                read_old = self.session["left"]
                changed = f"(define-record-type <gesture> ({ctor}) gesture? {fields})"
                self.replace(source(1, "(define (more) 2)").replace(RECORD, changed)
                             .replace("gesture gesture? left", "gesture?"))
                self.assertFalse(self.session["gesture?"](old))
                self.assertEqual(read_old(old), 1)
                self.replace(source(1))
                self.run_scheme("(import (mixed))")

    def test_slots(self):
        pair = "(define-slot app #f)\n        (define-slot shot #f)"
        self.start(source(1, "(define (read-shot) shot)").replace("app shot", "read-shot app shot"))
        module = self.session._registry.modules["mixed"]
        saved = self.session["read-shot"]
        handle = object()
        self.session["decoder"] = handle
        self.run_scheme("(set! shot decoder)")
        for slots in ["(define-slot extra #f)" + pair,
                      "(define-slot shot #f) (define-slot app #f)", pair]:
            before = storage(module)
            self.replace(source(2).replace(pair, slots))
            self.assertIs(saved(), handle)
            self.assertIs(self.run_scheme("shot"), False)
            self.assertEqual(len(storage(module)) - len(before), slots.count("define-slot"))
        self.replace(source(3).replace("vector initial", "vector 42 initial")
                     .replace("storage 0", "storage 1"))
        self.assertIs(saved(), handle)
        self.assertIs(self.run_scheme("shot"), False)

    def test_dependency_and_macro(self):
        macro = self.root / "slots.sld"
        macro.write_text(f"""(define-library (slots) (export define-slot)
            (import (scheme base) (srfi 211 identifier-syntax)) (begin {SLOT}))""")
        (self.root / "client.sld").write_text("""
          (define-library (client)
            (import (scheme base) (prefix (mixed) m:)) (export query valid?)
            (begin (define held (m:gesture 1))
                   (define (valid?) (m:gesture? held))
                   (define (query) (list (m:run) m:shot))))""")
        text = source(1).replace(SLOT, "").replace("(srfi 69)", "(slots) (srfi 69)")
        self.start(text, "(client)")
        self.run_scheme("(set! shot 9)")
        macro.write_text(macro.read_text().replace("vector initial", "vector 42"))
        self.run_scheme("(reload-library! '(slots))")
        self.assertTrue(self.run_scheme("(equal? (query) '(1 9))"))
        self.replace(text.replace("+ count 1", "+ count 2"))
        self.assertFalse(self.run_scheme("(valid?)"))
        self.assertTrue(self.run_scheme("(equal? (query) '(2 9))"))
        self.run_scheme("(reload-library! '(client))")
        self.assertTrue(self.run_scheme("(equal? (query) '(2 42))"))
        self.assertTrue(self.run_scheme("(valid?)"))

    def test_include_and_new_state(self):
        part = self.root / "logic.scm"
        part.write_text("(define (logic) 1)")
        text = source(1, '(include "logic.scm")').replace("app shot", "logic app shot")
        self.start(text)
        part.write_text("""
          (define added (vector 4))
          (define (a n) (if (zero? n) added (b (- n 1))))
          (define (b n) (a n))
          (define (logic) (a 1))""")
        self.replace(text)
        old = self.session["logic"]()
        self.replace(text.replace("count 0", "count 100"))
        self.assertEqual(self.run_scheme("count"), 100)
        self.assertIsNot(old, self.session["logic"]())
        saved = self.session["logic"]
        part.write_text("(define (logic) 3)")
        self.replace(text)
        self.assertEqual(self.session["logic"](), 3)
        with self.assertRaises(NameError):
            saved()

    def test_rejections(self):
        self.start(source(1))
        self.run_scheme("(tick!)")
        old = self.run_scheme("app")
        for text, error in [
            ("(", IncompleteInput), (source(2, "(define-slot broken)"), SyntaxError),
            (source(2, "(define fresh (error \"init\"))"), SchemeError),
        ]:
            with self.assertRaises(error):
                self.replace(text)
            self.assertIs(self.run_scheme("app"), old)
            self.assertEqual(self.session["run"](), 2)
        from ocotillo.lang import module

        emit = module._code

        def fail(tree, filename, *args, **kwargs):
            if str(filename).endswith("mixed.sld"):
                raise SyntaxError("compiler")
            return emit(tree, filename, *args, **kwargs)

        with patch.object(module, "_code", fail):
            with self.assertRaisesRegex(SyntaxError, "compiler"):
                self.replace(source(3))
        self.assertIs(self.run_scheme("app"), old)

    def test_string_replacement_is_complete(self):
        self.start(source(1))
        self.run_scheme("(tick!)")
        self.session["edit"] = """
          (define-library (mixed) (import (scheme base)) (export run)
            (begin (define (run) (+ count 2))))"""
        self.run_scheme("(reload-library-from-string! '(mixed) edit)")
        with self.assertRaises(NameError):
            self.session["run"]()

    def test_initializer_effects(self):
        (self.root / "factory.sld").write_text("""
          (define-library (factory) (import (scheme base)) (export allocate)
            (begin (define allocate (make-parameter #f))))""")
        self.run_scheme("(import (factory))")
        calls = []

        def allocate():
            calls.append(object())
            return calls[-1]

        self.session["allocate!"] = allocate
        self.run_scheme("(allocate allocate!)")
        text = source(1).replace("(srfi 69)", "(factory) (srfi 69)").replace(
            "(define handle (dict))", "(define handle ((allocate)))")
        self.start(text)
        self.assertIs(self.run_scheme("app"), calls[0])
        added = text.replace("(define count", "(define fresh ((allocate))) (define count")
        self.replace(added)
        self.assertEqual(len(calls), 3)
        self.assertIs(self.run_scheme("app"), calls[2])
        with self.assertRaisesRegex(SchemeError, "failed"):
            self.replace(added.replace("(set! app handle)", '(error "failed")'))
        self.assertEqual(len(calls), 5)
        self.assertIs(self.run_scheme("app"), calls[2])

    def test_batch(self):
        (self.root / "next.sld").write_text("""
          (define-library (next) (import (scheme base) (mixed))
            (export result) (begin (define result (run))))""")
        self.start(source(1), "(next)")
        events = []
        self.session["emit"] = events.append
        self.run_scheme("(define saved-items items)")
        for tail in ["(error \"prepare\")", "(reload-library! '(absent))", "(values)"]:
            action = f"""(call-with-reload-transaction (lambda ()
              (reload-on-rollback! (lambda () (emit 0)))
              (reload-on-commit! (lambda () (emit 1)))
              (vector-set! saved-items 0 9)
              {RELOAD} (reload-library! '(next)) {tail}))"""
            if tail != "(values)":
                with self.assertRaises(Exception):
                    self.replace(source(2), action)
                self.assertEqual(self.run_scheme("result"), 1)
                self.assertEqual(self.run_scheme("(vector-ref items 0)"), 9)
            else:
                self.replace(source(2), action)
                self.assertEqual(self.run_scheme("result"), 2)
        self.assertEqual(events, [0, 0, 1])


@unittest.skipUnless(os.getenv("OCOTILLO_MIXED_SIBLINGS"), "opt-in sibling sources")
class CairnReload(unittest.TestCase):
    def test_session_only(self):
        """Copy only session/model sources. Never load the application entry."""
        parent = Path(__file__).resolve().parents[2]
        reactive = parent / "ocotillo-reactive/src/ocotillo_reactive"
        cairn = parent / "cairn/src"
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("cairn_session.sld", "app/state.scm", "cairn_model.sld",
                         "tracking/regions.scm", "tracking/observations.scm",
                         "viewport/geometry.scm"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(cairn / name, root / name)
            for name in ("dev-libs", "scheme"):
                shutil.copytree(reactive / name, root / name,
                                ignore=shutil.ignore_patterns("*.py", "__pycache__"))
            session = Session(library_path=[root / "dev-libs", root / "scheme", root])
            evaluate = session.eval
            evaluate("""(import (scheme base) (reactive) (reactive revision) (ocotillo reload))
                        (define scope (make-revision-scope))""")
            session["initial"] = lambda: evaluate("(import (cairn session))")
            handle = object()
            events = []
            session["decoder"] = handle
            session["emit"] = events.append
            evaluate("(call-with-revision scope initial)")
            evaluate("""
              (define original history)
              (define drag-instance (slide 1 2))
              (set! shot decoder) (set! app decoder) (set! frame 127)
              (undoable (set! selected 4))
              (define cancel (watch frame emit))
            """)
            self.assertIs(evaluate("app"), handle)
            self.assertIs(evaluate("shot"), handle)
            self.assertEqual(evaluate("frame"), 127)
            self.assertEqual(evaluate("selected"), 4)
            part = root / "app/state.scm"
            original = part.read_text()
            action = """(call-with-reload-transaction (lambda ()
              (stage-revision! scope (lambda () (reload-library! '(cairn session))))))"""
            part.write_text(original.replace("(not (memv id locked))", "#f"))
            self.assertTrue(evaluate("(editable? 1)"))
            evaluate(action)
            self.assertFalse(evaluate("(editable? 1)"))
            self.assertIs(evaluate("shot"), False)
            self.assertIs(evaluate("app"), False)
            self.assertFalse(evaluate("(slide? drag-instance)"))
            self.assertFalse(evaluate("(eq? original history)"))
            self.assertEqual(evaluate("frame"), 127)
            self.assertEqual(evaluate("selected"), 4)
            evaluate("(undo history)")
            self.assertIs(evaluate("selected"), False)
            evaluate("(redo history)")
            self.assertEqual(evaluate("selected"), 4)
            extra = """
              (define-reactive extra 3)
              (define-computed total-frame (+ frame extra))
              (define (observe f) (watch total-frame f))
            """
            lib = root / "cairn_session.sld"
            lib.write_text(lib.read_text().replace("(export ", "(export observe extra "))
            part.write_text(original + extra)
            evaluate(action)
            evaluate("(import (only (cairn session) observe extra))")
            evaluate("(define stop (observe emit)) (set! extra 5)")
            self.assertEqual(events[-1], 132)
            part.write_text(original + extra.replace("+ frame extra", "+ frame extra 1"))
            evaluate(action)
            self.assertEqual(events[-1], 133)
            part.write_text(original + extra.replace("(+ frame extra)", '(error "computed")'))
            with self.assertRaisesRegex(Exception, "computed"):
                evaluate(action)
            evaluate("(set! extra 6)")
            self.assertEqual(events[-1], 134)
            evaluate("(stop) (cancel) (dispose-revision-scope! scope)")
