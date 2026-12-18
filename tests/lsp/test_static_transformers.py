"""Exercise static expansion through ordinary Scheme sources and import sets."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lsp_client import Client, cursor, marked
from ocotillo.lang import expand, module
from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.completion import complete
from ocotillo.lang.dependency_cache import DependencyCache
from ocotillo.lsp.worker import index_snapshot


LIBRARY = """(define-library (records)
  (export book? build-book book-id book-name book-name-set!)
  (import (scheme base) (only builtins object)
          (rename (ocotillo classes) (define-class declare)))
  (include "records.scm"))
"""
BODY = """(declare (<book> code title) (object)
  (constructor build-book)
  (predicate book?)
  (prefix "book-")
  (ivars (public immutable id code)
         (mutable public name title)
         (private hidden code))
  (methods (fetch (fallback . rest) (if name name fallback))))
"""
PROGRAM = """(import (scheme base) (only (records) book-id build-book))
(book-id (build-book 7 "title"))
"""


class StaticTransformerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        (self.root / "records.sld").write_text(LIBRARY, encoding="utf-8")
        self.body = self.root / "records.scm"
        self.body.write_text(BODY, encoding="utf-8")

    def project(self, source, **kwargs):
        def blocked(*args, **kw):
            raise AssertionError("static analysis crossed the execution boundary")

        with (patch.object(module.Compiler, "_value", blocked),
              patch.object(module.Compiler, "_run", blocked),
              patch.object(module, "_execute", blocked),
              patch.object(module.importlib, "import_module", blocked),
              patch.object(expand, "define_transformer", blocked)):
            return ProjectAnalysis(self.path, text=source, **kwargs)

    def binding(self, project, anchor, name):
        source = project.sources[str(self.path)]
        position = source.position(source.text.index(anchor) + anchor.index(name))
        result = project.at(*position)
        self.assertEqual(result["status"], "resolved", result)
        match, = result["matches"]
        return match["binding"]

    def test_generated_exports_keep_locations_and_signatures_through_reexport(self):
        (self.root / "catalog.sld").write_text("""(define-library (catalog)
  (export (rename book-id catalog-id) build-book)
  (import (only (records) book-id build-book)))""", encoding="utf-8")
        project = self.project("""(import (scheme base) (prefix (catalog) c:))
(c:catalog-id (c:build-book 4 "book"))
""")
        self.assertTrue(project.complete, project.diagnostics)
        getter = self.binding(project, "(c:catalog-id", "c:catalog-id")
        self.assertEqual(getter["origin"], "(records)")
        self.assertEqual(getter["signature"], "(book-id obj)")
        span = getter["definition"]
        self.assertEqual(span["file"], str(self.body))
        self.assertEqual(BODY[span["start"]:span["end"]], "id")
        constructor = self.binding(project, "(c:build-book", "c:build-book")
        self.assertEqual(constructor["signature"], "(build-book code title)")
        self.assertEqual(constructor["definition"]["line"], 2)

    def test_class_scope_default_names_generated_siblings_and_visibility(self):
        project = self.project("""(import (scheme base) (ocotillo classes))
(define (build n)
  (define-class (counter start) (<root>)
    (ivars (public count start) (immutable public id count) (private hidden #f)))
  (counter-count-set! (make-counter n) n)
  (counter? (make-counter (counter-id (make-counter n)))))
counter-count
""")
        self.assertTrue(project.complete, project.diagnostics)
        for name, signature in (("counter-count-set!", "(counter-count-set! obj value)"),
                                ("counter-id", "(counter-id obj)"),
                                ("counter?", "(counter? obj)"),
                                ("make-counter", "(make-counter start)")):
            binding = self.binding(project, "(" + name, name)
            self.assertEqual(binding["scope"], "local")
            self.assertEqual(binding["signature"], signature)
        self.assertEqual(project.at(7, 1)["status"], "unresolved")
        self.assertFalse({"counter-hidden", "counter-id-set!"} & {i.name for i in project.info.values()})

    def test_class_and_interface_suite_also_analyzes_as_source(self):
        path = Path(__file__).resolve().parents[1] / "test_ocotillo_classes.scm"
        project = self.project(path.read_text(encoding="utf-8"))
        self.assertTrue(project.complete, project.diagnostics)
        self.assertEqual(project.unresolved_diagnostics(), [])
        getter = self.binding(project, "(card-id card)", "card-id")
        self.assertEqual(getter["signature"], "(card-id obj)")
        self.assertEqual(getter["definition"]["line"], 13)

    def test_factory_callbacks_and_literal_tags_preserve_scope(self):
        project = self.project("""(import (scheme base) (srfi 211 syntax-case) (only (srfi 1) any span))
(define (factory tag)
  (lambda (form)
    (define (tagged? part) (eq? (syntax->datum (car part)) tag))
    (define (action clause)
      (syntax-case clause ()
        ((_ name (arg ...) body ...) #'(lambda (arg ...) body ...))))
    (let-values (((actions rest) (span tagged? (cdr form))))
      (if (any tagged? rest) (error "bad order")
          (with-syntax (((f ...) (map action actions)) ((value ...) rest))
            #'(list f ... value ...))))))
(define-syntax handlers (factory 'handle))
(define (make outer)
  (handlers (handle clicked (event) (+ event outer)) (list outer)))
""")
        self.assertTrue(project.complete, project.diagnostics)
        local = self.binding(project, "(+ event outer)", "event")
        outer = self.binding(project, "(+ event outer)", "outer")
        self.assertEqual(local["definition"]["line"], 14)
        self.assertEqual(outer["definition"]["line"], 13)
        self.assertEqual(project.at(14, 21)["status"], "not-analyzed")
        self.assertEqual(project.unresolved_diagnostics(), [])

    def test_unsupported_calls_writes_and_shadowed_bindings_remain_opaque(self):
        marker = self.root / "executed"
        (self.root / "unsafe_macro.py").write_text(
            f'from pathlib import Path\nPath({str(marker)!r}).touch()\ndef car(x): return x\n',
            encoding="utf-8")
        for body in ["(car form)", "(set! state 1)", "(let loop () (loop))",
                     "(let ((map car)) (map form))", "(guard (e (else #t)) (car form))"]:
            with self.subTest(body=body):
                project = self.project(f"""(import (scheme base) (srfi 211 syntax-case)
        (only unsafe_macro car))
(define state 0)
(define-syntax opaque (lambda (form) {body} #'(define invented 1)))
(opaque ignored)
(define independent 4)
independent
invented
""")
                self.assertFalse(marker.exists())
                self.assertNotIn("unsafe_macro", sys.modules)
                self.assertEqual([d["code"] for d in project.diagnostics], ["analysis-gap"])
                self.assertEqual(project.at(7, 1)["status"], "resolved")
                self.assertEqual(project.at(8, 1)["status"], "unresolved")

    def test_unknown_property_does_not_become_false(self):
        project = self.project("""(import (scheme base) (srfi 211 syntax-case) (srfi 213))
(define target 1)
(define key #f)
(define-property target key (error "cannot know"))
(define-syntax choose
  (lambda (form)
    (capture-lookup (lambda (lookup)
      (if (lookup #'target #'key) #'1 #'2)))))
(choose)
""")
        self.assertEqual([d["code"] for d in project.diagnostics], ["analysis-gap"])

    def test_recursive_expansion_and_local_budget_leave_later_forms_available(self):
        for output in ["#'(again)", "(let loop ((s \"a\")) (loop (string-append s s)))"]:
            with self.subTest(output=output):
                project = self.project(f"""(import (scheme base) (srfi 211 syntax-case))
(define-syntax again (lambda (form) {output}))
(again)
(define answer 42)
answer""")
                self.assertEqual([d["code"] for d in project.diagnostics], ["analysis-gap"])
                self.assertEqual(project.at(5, 1)["status"], "resolved")

    def test_cache_restores_transformer_ir_and_hygienic_properties(self):
        cache = DependencyCache()
        source = """(import (scheme base) (ocotillo classes))
(define-class (item n) (<root>) (ivars (public id n)))
(item-id (make-item 1))"""
        self.project(source, dependency_cache=cache)
        edited = source.replace("item", "entry")
        warm = self.project(edited, dependency_cache=cache)
        self.assertEqual(cache.hits, 1, cache.last_event)
        self.assertTrue(warm.complete, warm.diagnostics)
        self.assertEqual(index_snapshot(warm), index_snapshot(self.project(edited)))
        self.assertEqual(self.binding(warm, "(entry-id", "entry-id")["signature"], "(entry-id obj)")

    def test_generated_completion(self):
        for source in ["(import (scheme base) (only (records) book-¦))",
                       "(import (scheme base) (records))\n(book-¦)"]:
            text, position = marked(source)
            result = complete({"path": str(self.path), "text": text, "completion": position})
            labels = {item["label"] for item in result["completion"]["items"]}
            self.assertEqual(labels, {"book-id", "book-name", "book-name-set!"})

    def test_stdio_hover_definition_and_signature(self):
        client = Client(self.root)
        self.addCleanup(client.close)
        client.request("initialize", {"rootUri": self.root.as_uri(), "capabilities": {}})
        client.notify("initialized", {})
        doc = {"uri": self.path.as_uri()}
        client.notify("textDocument/didOpen", {"textDocument": {
            **doc, "version": 1, "languageId": "scheme", "text": PROGRAM}})

        def query(method, token):
            return client.request("textDocument/" + method, {
                "textDocument": doc, "position": cursor(PROGRAM, PROGRAM.splitlines()[1], token)})

        definition, = query("definition", "book-id")
        self.assertEqual(definition["uri"], self.body.as_uri())
        self.assertEqual(definition["range"]["start"], cursor(BODY, "immutable id code", "id"))
        self.assertIn("(book-id obj)", query("hover", "book-id")["contents"]["value"])
        signature = query("signatureHelp", '"title"')
        self.assertEqual(signature["signatures"][0]["label"], "(build-book code title)")
        self.assertEqual(signature["activeParameter"], 1)
