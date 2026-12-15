"""Signature help and import completion over real compiler metadata."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lsp_client import Client, marked
from ocotillo.lang.completion import complete
from ocotillo.lsp.worker import analyze
from ocotillo.lsp.server import Server


class EditorQueries(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        self.prefix = "(import (scheme base) (ocotillo python))\n"
        self.root.joinpath("helper.py").write_text(
            'from pathlib import Path\nPath(__file__).with_suffix(".ran").touch()\n'
            'def combine(value, /, count=2, *, sort_keys=False):\n'
            '    """Combine values."""\n    return value\n', encoding="utf-8"
        )

    def signature(self, source):
        text, position = marked(source)
        return analyze({"path": str(self.path), "text": text,
                        "signatureHelp": position})["signatureHelp"]

    def candidates(self, source):
        text, position = marked(source)
        return {item["label"]: item for item in complete({
            "path": str(self.path), "text": text, "completion": position
        })["completion"]["items"]}

    def test_scheme_signature_and_active_argument(self):
        result = self.signature(self.prefix +
            "(define (combine left right) (+ left right))\n(combine 1 ¦)")
        self.assertEqual(result["signatures"][0]["label"], "(combine left right)")
        self.assertEqual(result["activeParameter"], 1)
        result = self.signature(self.prefix +
            "(let ((f (lambda (a b) (+ a b)))) (f 1 ¦))")
        self.assertEqual(result["activeParameter"], 1)
        self.assertEqual(result["signatures"][0]["label"], "(f a b)")
        result = self.signature(self.prefix +
            "(define (f a . rest) a)\n(f 1 2 3 ¦")
        self.assertEqual(result["activeParameter"], 1)

    def test_python_and_keyword_signatures(self):
        result = self.signature(self.prefix + "(helper..combine 1 ¦)")
        self.assertEqual(result["activeParameter"], 1)
        self.assertEqual(result["signatures"][0]["label"],
                         "combine(value, /, count=2, *, sort_keys=False)")
        result = self.signature(self.prefix +
            "(call/kw helper..combine 1 (sort-keys ¦#t))")
        self.assertEqual(result["activeParameter"], 2)
        self.assertEqual(result["signatures"][0]["documentation"]["value"], "Combine values.")
        result = self.signature(self.prefix + '(.replace "hello" "l" ¦)')
        self.assertEqual(result["activeParameter"], 1)
        self.assertIn("str.replace", result["signatures"][0]["label"])
        self.assertFalse(self.root.joinpath("helper.ran").exists())

    def test_implicit_builtin_signature(self):
        result = self.signature(self.prefix + '(len ¦"abc")')
        self.assertEqual(result["signatures"][0]["label"], "len(obj, /)")
        self.assertEqual(result["activeParameter"], 0)

    def test_nested_and_unresolved_calls(self):
        prefix = self.prefix + "(define (f x y) x)\n"
        result = self.signature(prefix + "(f (f 1 ¦) 2)")
        self.assertEqual(result["activeParameter"], 1)
        self.assertIsNone(self.signature(prefix + "'(f 1 ¦)"))
        self.assertIsNone(self.signature(prefix + "(unknown 1 ¦)"))
        self.assertIsNone(self.signature(prefix + "(let ((f 1)) (f 1 ¦))"))

    def test_signature_queries_reuse_current_snapshot(self):
        server = Server()
        self.addCleanup(server.close)
        path = str(self.path)
        uri = self.path.as_uri()
        cases = (
            self.prefix + "(define (combine left right) (+ left right))\n(combine 1 ¦)",
            self.prefix + "(let ((f (lambda (a b) (+ a b)))) (f 1 ¦))",
            self.prefix + "(helper..combine 1 ¦)",
            self.prefix + "(call/kw helper..combine 1 (sort-keys ¦#t))",
            self.prefix + '(.replace "hello" "l" ¦)',
            self.prefix + "(define (f x y) x)\n(f (f 1 ¦) 2)",
            self.prefix + "(define (f x y) x)\n'(f 1 ¦)",
            self.prefix + "(unknown 1 ¦)",
            self.prefix + "(let ((f 1)) (f 1 ¦))",
            self.prefix + "(define (f a . rest) a)\n(f 1 2 3 ¦",
            self.prefix + "(define (f x) x)\n(set! f 1)\n(f ¦1)",
            self.prefix + "(define (f x) x)\n¦f",
        )
        for version, case in enumerate(cases, 1):
            text, position = marked(case)
            server.put(path, uri, text, version)
            server.snapshot(path)
            requests = server.worker.requests
            expected = self.signature(case)
            with self.subTest(case=case):
                self.assertEqual(server.editor_query(path, position, "signatureHelp"), expected)
                self.assertEqual(server.editor_query(path, position, "signatureHelp"), expected)
                self.assertEqual(server.worker.requests, requests)
        self.assertFalse(self.root.joinpath("helper.ran").exists())

    def test_bundled_numeric_project_and_bare_import_completion(self):
        self.assertIn("base", self.candidates("(import (scheme ba¦))"))
        self.assertIn("158", self.candidates("(import (srfi 15¦))"))
        self.assertIn("scheme", self.candidates("(import (sch¦))"))
        self.assertIn("math", self.candidates("(import ma¦)"))
        self.assertIn("helper", self.candidates("(import hel¦)"))
        self.root.joinpath("demo").mkdir()
        self.root.joinpath("demo", "widget.sld").write_text(
            "(define-library (demo widget) (export make-widget) "
            "(import (scheme base)) (begin (define (make-widget) 1)))",
            encoding="utf-8",
        )
        self.assertIn("widget", self.candidates("(import (demo wi¦"))
        self.assertFalse(self.candidates(self.prefix + "(+ 15¦ 1)"))
        self.assertFalse(self.candidates("'(import (scheme ba¦))"))
        self.assertFalse(self.candidates(self.prefix + "'(import (scheme ba¦))"))
        self.assertFalse(self.candidates("'(import (scheme ba¦"))

    def test_import_export_completion_and_nested_transforms(self):
        self.assertIn("string-length", self.candidates(
            "(import (only (scheme base) string-l¦))"))
        self.assertIn("string-length", self.candidates(
            "(import (except (scheme base) string-l¦))"))
        self.assertIn("string-length", self.candidates(
            "(import (rename (scheme base) (string-l¦ size)))"))
        self.assertIn("p:string-length", self.candidates(
            "(import (only (prefix (scheme base) p:) p:string-l¦))"))
        self.assertIn("combine", self.candidates("(import (only helper com¦))"))
        self.assertNotIn("string-length", self.candidates(
            "(import (only (scheme base) string-length string-l¦))"))
        self.assertFalse(self.root.joinpath("helper.ran").exists())

    def test_stdio_capability_and_request(self):
        client = Client(self.root)
        self.addCleanup(client.close)
        response = client.request("initialize", {"capabilities": {}})
        self.assertIn("signatureHelpProvider", response["capabilities"])
        client.notify("initialized", {})
        text, position = marked(self.prefix + "(helper..combine 1 ¦)")
        uri = self.path.as_uri()
        client.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": 1, "text": text,
        }})
        result = client.request("textDocument/signatureHelp", {
            "textDocument": {"uri": uri}, "position": position,
        })
        self.assertEqual(result["activeParameter"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
