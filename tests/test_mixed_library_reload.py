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
        self.run_scheme("(prepare-procedures! '(mixed))")
        self.replace(text.replace("+ count 1", "+ count 2"), "(revise-procedures! '(mixed))")
        self.assertEqual(len(calls), 1)
        self.assertIs(self.run_scheme("app"), calls[0])
        added = text.replace("(define count", "(define fresh ((allocate))) (define count")
        self.replace(added)
        self.assertEqual(len(calls), 3)
        self.assertIs(self.run_scheme("app"), calls[2])
        with self.assertRaisesRegex(SchemeError, "failed"):
            self.replace(added.replace("(set! app handle)", '(error "failed")'))
        self.assertEqual(len(calls), 5)
        self.assertIs(self.run_scheme("app"), calls[2])

    def test_selective(self):
        self.start(source(1), "(srfi 64)")
        self.run_scheme("""
          (prepare-procedures! '(mixed))
          (define old-run run)
          (define old-record (gesture 3))
          (tick!)
          (set! shot (vector 7))
        """)
        saved = {key: self.session[key] for key in
                 ("gesture", "gesture?", "left", "items", "cache", "tick!")}
        self.replace(source(2), "(define changed (revise-procedures! '(mixed)))")
        self.run_scheme("""
          (test-begin "selective procedures")
          (test-equal '(run) changed)
          (test-equal 3 (run))
          (test-equal 2 (old-run))
          (test-equal 1 count)
          (test-equal 7 (vector-ref shot 0))
          (test-assert (gesture? old-record))
          (test-equal 3 (left old-record))
          (define failures (test-runner-fail-count (test-runner-current)))
          (test-end "selective procedures")
        """)
        self.assertEqual(self.session["failures"], 0)
        for key, obj in saved.items():
            self.assertIs(self.session[key], obj)
        self.assertFalse(self.session.reload())
        self.assertTrue(self.run_scheme("(null? (revise-procedures! '(mixed)))"))

    def test_selective_control_forms(self):
        part = self.root / "tick.scm"
        part.write_text("(define (tick!) (vector-set! items 0 1))")
        self.start(source(1).replace("(define (tick!) (set! count (+ count 1)) count)",
                                     '(include "tick.scm")'))
        self.run_scheme("(prepare-procedures! '(mixed))")
        items = self.session["items"]
        for n, form in enumerate((
            "(if #t BODY #f)", "(when #t BODY)", "(unless #f BODY)",
            "(and #t BODY)", "(or #f BODY)", "(cond (#f #f) (else BODY))",
            "(when (and #t (or #f #t)) (unless #f BODY))",
        ), 2):
            with self.subTest(form=form):
                body = form.replace("BODY", f"(vector-set! items 0 {n})")
                part.write_text(f"(define (tick!) {body})")
                self.assertTrue(self.run_scheme("(equal? '(tick!) (revise-procedures! '(mixed)))"))
                self.assertIs(self.session["items"], items)
                self.assertEqual(items[0], n - 1)
                self.run_scheme("(tick!)")
                self.assertEqual(items[0], n)

    def test_selective_nested_transformer_refusal(self):
        part = self.root / "logic.scm"
        part.write_text(";; comment\n(define (run) 1)")
        text = source(0).replace("(srfi 69)", "(srfi 69) (only ocotillo.lang.core er-macro-transformer)")
        self.start(text.replace("(define (run) (+ count 0))", """
          (define-syntax effect
            (er-macro-transformer
              (lambda (form rename compare) (vector-set! items 0 99) 42)))
          (define-syntax indirect (syntax-rules () ((_) (effect))))
          (define-syntax forever (syntax-rules () ((_) (forever))))
          (include "logic.scm")"""))
        self.run_scheme("(prepare-procedures! '(mixed))")
        old = self.session["run"]
        for inner in ("effect", "indirect"):
            part.write_text(f";; comment\n(define (run)\n  (when #t\n    ({inner})\n    (effect)))")
            with self.assertRaises(SchemeError) as failure:
                self.run_scheme("(revise-procedures! '(mixed))")
            error = failure.exception
            self.assertIn("effect", error.message)
            self.assertIn("logic.scm:4", error.message)
            self.session["failure"] = error
            self.assertTrue(self.run_scheme("""
              (let ((info (error-object-irritants failure)))
                (equal? (list (car info) (cddr info)) '(body (run 4))))"""))
            self.assertIs(self.session["run"], old)
            self.assertEqual(self.session["items"][0], 1)
        part.write_text(";; comment\n(define (run) (forever))")
        with self.assertRaisesRegex(SchemeError, "expansion limit"):
            self.run_scheme("(revise-procedures! '(mixed))")
        part.write_text(";; comment\n(define (run) (and #t 42))")
        self.run_scheme("(revise-procedures! '(mixed))")
        self.assertEqual(self.session["run"](), 42)

    def test_selective_macro_cannot_mark_foreign_binding_assigned(self):
        from ocotillo.lang.syntax import ENVIRONMENT

        (self.root / "owner.sld").write_text("""
          (define-library (owner) (import (scheme base)) (export mutate)
            (begin (define private 7)
                   (define-syntax put (syntax-rules () ((_ x) (set! x 8))))
                   (define-syntax mutate
                     (syntax-rules () ((_) (put private))))))""")
        text = source(1).replace("(srfi 69)", "(owner) (srfi 69)")
        self.start(text)
        self.run_scheme("(prepare-procedures! '(mixed))")
        owner = vars(self.session._registry.modules["owner"])
        before = owner[ENVIRONMENT].assigned.copy()
        with self.assertRaisesRegex(SchemeError, "outside the library"):
            self.replace(text.replace("(+ count 1)", "(mutate)"), "(revise-procedures! '(mixed))")
        self.assertEqual(owner[ENVIRONMENT].assigned, before)
        self.assertEqual(owner["private"], 7)

    def test_selective_group(self):
        part = self.root / "logic.scm"
        part.write_text("""
          (define private 9)
          (define (a n) (if (zero? n) 0 (b (- n 1))))
          (define (b n) (if (zero? n) 1 (a (- n 1))))""")
        self.start(source(1, '(include "logic.scm")').replace("app shot", "a b app shot"))
        self.run_scheme("(prepare-procedures! '(mixed)) (set! shot 11)")
        part.write_text(part.read_text().replace("n) 0", "n) private").replace("n) 1", "n) shot"))
        self.run_scheme("(revise-procedures! '(mixed))")
        self.assertEqual(self.run_scheme("(a 6)"), 9)
        self.assertEqual(self.run_scheme("(b 6)"), 11)
        self.run_scheme("(set! shot 13)")
        self.assertEqual(self.run_scheme("(a 5)"), 13)

    def test_selective_refusals(self):
        self.start(source(1))
        action = "(revise-procedures! '(mixed))"
        with self.assertRaisesRegex(SchemeError, "prepare"):
            self.replace(source(1), action)
        with self.assertRaisesRegex(SchemeError, "before editing"):
            self.replace(source(2), "(prepare-procedures! '(mixed))")
        self.replace(source(1), "(prepare-procedures! '(mixed))")
        old = self.session["run"]
        for bad in [
            "(", source(2, '(error "do not run")'),
            source(2).replace("count 0", "count 99"),
            source(2).replace("run)", "run arg)"),
            source(2).replace("vector initial", "vector 42"),
            source(2).replace("x left", "y left"),
            source(2).replace("app shot", "app"),
            source(2).replace("(srfi 69)", "(scheme write)"),
            source(2).replace("+ count 2", "+ missing 2"),
            source(2).replace("+ count 2", "if"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(SchemeError) as failure:
                self.replace(bad, action)
            self.assertNotIn("do not run", str(failure.exception))
            self.assertIs(old, self.session["run"])
        self.replace(source(3), action)
        self.assertEqual(self.session["run"](), 3)

    def test_selective_never_invokes_transformer_or_initializer(self):
        text = source(1, """
          (define-syntax effect
            (er-macro-transformer
              (lambda (form rename compare) (vector-set! items 0 99) 42)))""")
        text = text.replace("(srfi 69)", "(srfi 69) (only ocotillo.lang.core er-macro-transformer)")
        self.start(text)
        self.run_scheme("(prepare-procedures! '(mixed)) (vector-set! items 0 7)")
        old = self.session["run"]
        self.path.write_text(text.replace("(define (run) (+ count 1))", "(define (run) (effect))"))
        self.assertTrue(self.run_scheme("""
          (guard (e (else (let ((info (error-object-irritants e)))
                            (and (eq? (car info) 'body)
                                 (eq? (car (cddr info)) 'run)))))
            (revise-procedures! '(mixed)) #f)"""))
        self.assertIs(self.session["run"], old)
        self.assertEqual(self.run_scheme("(vector-ref items 0)"), 7)
        self.replace(text.replace("+ count 1", "+ count 3"), "(revise-procedures! '(mixed))")
        self.assertEqual(self.run_scheme("(vector-ref items 0)"), 7)
        self.assertEqual(self.run_scheme("(tick!)"), 3)

    def test_selective_cached_alias(self):
        self.start(source(1))
        (self.root / "api.sld").write_text("""
          (define-library (api) (import (rename (only (mixed) run) (run go)))
            (export go))""")
        other = Session(library_path=[self.root])
        other.load(source="(import (prefix (api) ui:) (ocotillo reload))")
        other.eval("(prepare-procedures! '(mixed))")
        self.path.write_text(source(2))
        other.eval("(revise-procedures! '(mixed))")
        self.assertEqual(other.eval("(ui:go)"), 2)
        self.assertEqual(self.session["run"](), 1)

    def test_full_reload_retained_transformer(self):
        """An escaped identifier transformer can still compile a new old-slot read."""
        self.start(source(0))
        self.run_scheme("(set! shot 17)")
        macros = self.session._compiler.module.macros
        macros["previous"] = macros["shot"]
        self.replace(source(1))
        self.assertIs(self.run_scheme("shot"), False)
        self.assertEqual(self.run_scheme("previous"), 17)
        self.run_scheme("(set! previous 19)")
        self.assertIs(self.run_scheme("shot"), False)
        self.assertEqual(self.run_scheme("previous"), 19)

    def test_selective_macro_redefinition(self):
        text = source(0, """
          (define-syntax overwrite
            (syntax-rules () ((_ f) (define (f) 91))))
          (overwrite run)""")
        self.start(text)
        cached = Session(library_path=[self.root])
        cached.load(source="(import (mixed) (ocotillo reload))")
        for app in (self.session, cached):
            app.eval("(prepare-procedures! '(mixed))")
        self.path.write_text(text.replace("+ count 0", "+ count 1"))
        for app in (self.session, cached):
            with self.assertRaisesRegex(SchemeError, "not stable"):
                app.eval("(revise-procedures! '(mixed))")
            self.assertEqual(app["run"](), 91)

    def test_consecutive_rejections_discard_literal_tracking(self):
        from ocotillo import libraries

        self.start(source(0))
        self.run_scheme("(prepare-procedures! '(mixed))")
        original = source(1).replace("(+ count 1)", "'(shared 1)")
        self.replace(original, "(revise-procedures! '(mixed))")
        module = self.session._registry.modules["mixed"]
        tracker = vars(module)[libraries.CODE_TRACKER]
        before = set(tracker.readers)
        for n in range(100):
            candidate = source(0).replace("(+ count 0)", f"'(candidate{n} shared)")
            with self.assertRaisesRegex(SchemeError, "reject"):
                self.replace(candidate, """
                  (call-with-reload-transaction (lambda ()
                    (revise-procedures! '(mixed)) (error "reject")))""")
        self.assertEqual(set(tracker.readers), before)
        self.assertTrue(self.run_scheme("(equal? (run) '(shared 1))"))
        self.assertLess(sum(map(len, tracker.readers.values())), 10)

    def test_selective_rollback(self):
        self.start(source(1))
        self.run_scheme("(prepare-procedures! '(mixed))")
        old = self.session["run"]
        with self.assertRaisesRegex(SchemeError, "validate"):
            self.replace(source(2), """
              (call-with-reload-transaction (lambda ()
                (revise-procedures! '(mixed))
                (if (= (run) 2) (error "validate") (error "not published"))))""")
        self.assertIs(self.session["run"], old)
        self.run_scheme("(revise-procedures! '(mixed))")
        self.assertEqual(self.session["run"](), 2)
        self.replace(source(3))
        with self.assertRaisesRegex(SchemeError, "prepare"):
            self.run_scheme("(revise-procedures! '(mixed))")

    def test_selective_lifetime(self):
        self.start(source(0))
        self.run_scheme("(prepare-procedures! '(mixed))")
        module = self.session._registry.modules["mixed"]
        slots = storage(module)
        for n in range(1, 201):
            self.replace(source(n), "(revise-procedures! '(mixed))")
            with self.assertRaisesRegex(SchemeError, "reject"):
                self.replace(source(-n), """
                  (call-with-reload-transaction (lambda ()
                    (revise-procedures! '(mixed)) (error "reject")))""")
            self.assertEqual(self.session["run"](), n)
            self.assertEqual(storage(module).keys(), slots.keys())
            for key, value in slots.items():
                self.assertIs(vars(module)[key], value)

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
    def copy_session(self, root):
        """Copy library sources into an isolated project before any imports."""
        parent = Path(__file__).resolve().parents[2]
        reactive = parent / "ocotillo-reactive/src/ocotillo_reactive"
        cairn = parent / "cairn/src"
        for name in ("cairn_session.sld", "app/state.scm", "cairn_model.sld",
                     "tracking/regions.scm", "tracking/observations.scm",
                     "viewport/geometry.scm"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cairn / name, root / name)
        for name in ("dev-libs", "scheme"):
            shutil.copytree(reactive / name, root / name,
                            ignore=shutil.ignore_patterns("*.py", "__pycache__"))
        session = Session(library_path=[root / "dev-libs", root / "scheme", root])
        return session, cairn

    def test_tick_in_session(self):
        """Run Cairn's actual tick with native operations replaced by stand-ins."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            session, cairn = self.copy_session(root)
            flow = (cairn / "app/flow.scm").read_text()
            start = flow.index("(define (tick! dt)")
            tick = flow[start:flow.index("\n\n", start)]
            part = root / "app/tick.scm"
            part.write_text(tick)
            lib = root / "cairn_session.sld"
            lib.write_text(lib.read_text().replace("(export ", "(export tick! ").replace(
                '(include "app/state.scm")', """
                (include "app/state.scm")
                (begin
                  (define (poll-track-index!) #f)
                  (define (advance-zoom! dt) #f)
                  (define (sync-placement-pointer!) #f)
                  (define (advance-slide! motion dt) #f)
                  (define (advance-strip! dt) #f)
                  (define (advance-follow! motion dt) #f)
                  (define (shot-fps shot) 24)
                  (define (playback-tick! dt . rest) dt)
                  (define (advance-tracks!) #f)
                  (define (stop!) #f))
                (include "app/tick.scm")"""))
            evaluate = session.eval
            evaluate("""(import (scheme base) (reactive) (reactive revision) (ocotillo reload))
                        (define scope (make-revision-scope))""")
            session["initial"] = lambda: evaluate("(import (cairn session))")
            evaluate("(call-with-revision scope initial)")
            events = []
            session["emit"] = events.append
            session["decoder"] = object()
            evaluate("""
              (prepare-procedures! '(cairn session))
              (define original history)
              (set! shot decoder)
              (set! playing? #t)
              (set! playback-remainder 0)
              (define cancel (watch left-width emit))
              (tick! 1)""")
            self.assertEqual(evaluate("playback-remainder"), 1)
            part.write_text(tick.replace("(advance-zoom! dt)",
                                         "(set! left-width 233)\n  (advance-zoom! dt)"))
            self.assertTrue(evaluate("(equal? '(tick!) (revise-procedures! '(cairn session)))"))
            self.assertEqual(events, [220])
            evaluate("(tick! 2)")
            self.assertEqual(events, [220, 233])
            self.assertEqual(evaluate("playback-remainder"), 2)
            self.assertIs(evaluate("shot"), session["decoder"])
            self.assertTrue(evaluate("(eq? original history)"))
            evaluate("(cancel) (dispose-revision-scope! scope)")

    def test_session_only(self):
        """Copy only session/model sources. Never load the application entry."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            session, _ = self.copy_session(root)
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
            evaluate("(prepare-procedures! '(cairn session))")
            evaluate("(define stop-index (watch (length (at-frame 127)) emit))")
            session_module = session._registry.modules["cairn_session"]
            before = vars(session_module).copy()
            part.write_text(original.replace("(not (memv id locked))", "#f"))
            self.assertTrue(evaluate("(editable? 1)"))
            evaluate("(revise-procedures! '(cairn session))")
            self.assertFalse(evaluate("(editable? 1)"))
            self.assertIs(evaluate("shot"), handle)
            self.assertIs(evaluate("app"), handle)
            self.assertTrue(evaluate("(slide? drag-instance)"))
            self.assertEqual(evaluate("(slide-left drag-instance)"), 2)
            self.assertTrue(evaluate("(eq? original history)"))
            for key, value in before.items():
                if key.startswith("_Z_syntax_rules_") or key == "_macro_":
                    self.assertIs(vars(session_module)[key], value, key)
            evaluate("(undo history)")
            self.assertIs(evaluate("selected"), False)
            evaluate("(redo history)")
            self.assertEqual(evaluate("selected"), 4)
            evaluate("(set! points '((4 127)))")
            self.assertEqual(events[-1], 1)
            evaluate("(set! points '()) (stop-index)")
            self.assertEqual(events[-1], 0)
            evaluate("(set! frame 128) (set! frame 127)")
            self.assertEqual(events[-2:], [128, 127])
            # Exercise the existing whole-library path on the same edit.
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
