"""Compiler-backed completion through the real LSP transport."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lsp_client import Client, marked
from ocotillo.lang.completion import complete
from ocotillo.lsp.worker import analyze
from ocotillo.lang.read import IncompleteInput, SourceReader, SyntaxSourceReader
from ocotillo.lang.source_cache import SourceCache
from ocotillo.lsp.server import Server


class CompletionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        self.cache = SourceCache()

    def candidates(self, source, **options):
        text, position = marked(source)
        response = complete({
            "path": str(self.path), "text": text,
            "completion": position, **options,
        }, source_cache=self.cache)["completion"]
        return {item["label"]: item for item in response["items"]}

    def test_actual_imports_and_incomplete_application(self):
        items = self.candidates(
            "(import (scheme base) (ocotillo futures))\n(tou¦"
        )
        self.assertEqual(set(items), {"touch"})
        self.assertEqual(items["touch"]["kind"], 3)
        self.assertIn("touch", items["touch"]["detail"])
        self.assertIn("timeout thunk", items["touch"]["documentation"]["value"])
        self.assertEqual(items["touch"]["textEdit"], {
            "range": {"start": {"line": 1, "character": 1},
                      "end": {"line": 1, "character": 4}},
            "newText": "touch",
        })

    def test_only_except_prefix_rename_reexports_actual_names(self):
        self.root.joinpath("helper.sld").write_text(
            "(define-library (helper) (export (rename touch wait-now)) "
            "(import (only (ocotillo futures) touch)))",
            encoding="utf-8",
        )
        items = self.candidates(
            "(import (scheme base) (prefix (only (helper) wait-now) f:))\n(f:wa¦"
        )
        self.assertEqual(set(items), {"f:wait-now"})
        self.assertEqual(items["f:wait-now"]["kind"], 3)
        self.assertEqual(set(self.candidates(
            "(import (scheme base) (rename (except (ocotillo futures) touch) "
            "(await wait-for)))\n(wai¦"
        )), {"wait-for"})
        self.assertFalse(self.candidates(
            "(import (scheme base) (only (ocotillo futures) async))\n(tou¦"
        ))

    def test_parallel_and_sequential_let_have_different_initializer_scope(self):
        prefix = "(import (scheme base))\n(define abc-outer 1)\n"
        parallel = self.candidates(prefix + "(let ((abc-local 2) (y abc-¦)) y)")
        sequential = self.candidates(prefix + "(let* ((abc-local 2) (y abc-¦)) y)")
        self.assertEqual(set(parallel), {"abc-outer"})
        self.assertEqual(set(sequential), {"abc-outer", "abc-local"})

    def test_lambda_internal_definition_and_nested_incomplete_lists(self):
        items = self.candidates("""(import (scheme base))
(define (calculate input-value)
  (define intermediate 5)
  (let ((index 1))
    (+ in¦""")
        self.assertEqual(
            {label for label, item in items.items() if item["detail"] == "local binding"},
            {"input-value", "intermediate", "index"},
        )
        self.assertIn("integer?", items)
        self.assertIn("inexact", items)
        self.assertEqual(items["input-value"]["detail"], "local binding")

    def test_letrec_initializers_and_current_procedure_use_actual_bindings(self):
        prefix = "(import (scheme base))\n"
        for form in ("letrec", "letrec*"):
            with self.subTest(form=form):
                items = self.candidates(prefix + f"({form} ((abc-a (lambda () abc-¦)) (abc-b 42)) abc-a)")
                self.assertEqual(set(items), {"abc-a", "abc-b"})
        items = self.candidates(prefix + "(define (abc-recursive n) (abc-re¦")
        self.assertEqual(set(items), {"abc-recursive"})

    def test_shadowing_keeps_only_the_innermost_binding(self):
        items = self.candidates(
            "(import (scheme base) (ocotillo futures))\n"
            "(let ((touch 42)) (tou¦"
        )
        self.assertEqual(set(items), {"touch"})
        self.assertEqual(items["touch"]["kind"], 6)
        self.assertEqual(items["touch"]["detail"], "local binding")

    def test_macro_hygiene_and_duplicated_argument_contexts(self):
        items = self.candidates("""(import (scheme base))
(define (visible x) x)
(define-syntax inside
  (syntax-rules () ((_ expr) (let ((hidden-temporary 1)) expr))))
(inside (vis¦""")
        self.assertEqual(set(items), {"visible"})
        hidden = self.candidates("""(import (scheme base))
(define-syntax inside
  (syntax-rules () ((_ expr) (let ((hidden-temporary 1)) expr))))
(inside (hid¦""")
        self.assertFalse(hidden)
        # The same written argument has different local variables in the
        # two expansion contexts. Neither generated name is writable here.
        items = self.candidates("""(import (scheme base))
(define (visible x) x)
(define-syntax twice
  (syntax-rules () ((_ expr) (list (let ((hidden 1)) expr)
                                  (let ((hidden 2)) expr)))))
(twice (vis¦""")
        self.assertEqual(set(items), {"visible"})

    def test_implicit_builtin_expression_completion(self):
        prefix = "(import (scheme base))\n"
        for spelling, name, kind in (("le", "len", 3), ("pri", "print", 3),
                                     ("st", "str", 7), ("dic", "dict", 7)):
            with self.subTest(name=name):
                items = self.candidates(prefix + f"({spelling}¦")
                self.assertIn(name, items)
                self.assertEqual(items[name]["kind"], kind)
                self.assertTrue(items[name]["documentation"]["value"])
        self.assertEqual(self.candidates(prefix + "(le¦ 1)")["len"]["detail"],
                         "len(obj, /)")
        self.assertIn("len", self.candidates("(import (only (scheme base) +))\n(+ le¦ 1)"))
        self.assertFalse(self.candidates(prefix + "(__imp¦"))
        self.assertFalse(self.candidates(prefix + "(_Z_¦"))
        for expression in ("'le¦", '"le¦"', "; le¦", "(define le¦ 1)",
                           "(lambda (le¦) 1)", "(set! le¦ 1)"):
            with self.subTest(expression=expression):
                self.assertNotIn("len", self.candidates(prefix + expression))

    def test_implicit_builtin_completion_respects_scheme_bindings(self):
        prefix = "(import (scheme base))\n"
        restricted = "(import (only (scheme base) +))\n"
        for name in ("abs", "any", "filter", "format", "hash", "list", "map",
                     "max", "min", "round", "zip"):
            with self.subTest(name=name):
                self.assertNotIn(name, self.candidates(restricted + f"({name}¦"))
        self.assertNotEqual(self.candidates(prefix + "(lis¦")["list"]["detail"],
                            "builtins")
        self.assertEqual(self.candidates(prefix + "(let ((len 1)) (le¦))")["len"]["detail"],
                         "local binding")
        self.assertEqual(self.candidates(prefix + "(define (len x y) x)\n(le¦")["len"]["detail"],
                         "(len x y)")
        self.assertEqual(self.candidates(prefix + "(define (use-len) (le¦ 1))\n"
                         "(define (len x) x)")["len"]["detail"], "(len x)")
        self.assertNotIn("len", self.candidates(prefix + "(define (f) (le¦ 1))\n"
                                                "(set! len 1)"))
        self.assertNotIn("len", self.candidates(prefix + "(le¦ 1)\n(import (missing lib))"))
        self.assertNotIn("len", self.candidates(prefix + '(le¦ 1)\n"unfinished'))
        # Explicit import of a reserved builtin is still supported.
        items = self.candidates(prefix + "(import (rename (only builtins list) (list py-list)))\n(py-li¦")
        self.assertIn("py-list", items)
        self.assertEqual(items["py-list"]["kind"], 7)

    def test_implicit_builtin_receiver_methods(self):
        prefix = "(import (scheme base) (ocotillo python))\n"
        for expression, expected in (
            ('(.upp¦ (str 42))', ".upper"),
            ('(.bit_l¦ (int 42))', ".bit_length"),
            ('(.ge¦ (dict) "key")', ".get"),
            ('(.ad¦ (set))', ".add"),
            ('(.coun¦ (tuple))', ".count"),
            ('(.dec¦ (bytes))', ".decode"),
            ('(.upp¦ (bytearray))', ".upper"),
            ('(define text (str 42))\n(.upp¦ text)', ".upper"),
            ('(let ((text (str 42))) (.upp¦ text))', ".upper"),
            ('(let* ((text (str 42)) (alias text)) (.upp¦ alias))', ".upper"),
            ('(define text (str 42))\n(define alias text)\n(.upp¦ alias', ".upper"),
            ('(let ((str 1)) str)\n(.upp¦ (str 42))', ".upper"),
            ('(import (only builtins str))\n(.upp¦ (str 42))', ".upper"),
            ('(import (rename (only builtins list) (list py-list)))\n(.app¦ (py-list))', ".append"),
            ('(.app¦ (builtins..list))', ".append"),
        ):
            with self.subTest(expression=expression):
                self.assertIn(expected, self.candidates(prefix + expression))
        for expression in (
            '(.app¦ (list 1 2))',
            "(.app¦ '(1 2))",
            '(.upp¦ (unknown 42))',
            '(.upp¦ (let ((str 1)) (str 42)))',
            '(let ((str (lambda (x) x))) (.upp¦ (str 42)))',
            '(define (str x) x)\n(.upp¦ (str 42))',
            '(define (f) (.upp¦ (str 42)))\n(define (str x) x)',
            '(define text (str 42))\n(.upp¦ text)\n(set! str 1)',
            '(define text (str 42))\n(.upp¦ text)\n(set! text 1)',
            '(define text (str 42))\n(.upp¦ text)\n(import (only builtins str))',
            '(import (only builtins str))\n(define text (str 42))\n(.upp¦ text)\n(define (str x) x)',
            '(define text (str 42))\n(.upp¦ text)\n(import (missing lib))',
            '(define text (str 42))\n(.upp¦ text)\n"unfinished',
        ):
            with self.subTest(expression=expression):
                self.assertFalse(self.candidates(prefix + expression))
        for body, method, expected in (
            ('(.upper (str 42))', ".upper", "str.upper()"),
            ('(define value (dict))\n(.get value "key")', ".get", "dict.get"),
        ):
            result = analyze({"path": str(self.path), "text": prefix + body})
            event = next(event for event in result["occurrences"] if event["name"] == method)
            binding = result["bindings"][event["binding"]]
            self.assertEqual(binding["status"], "resolved")
            self.assertTrue(binding["signature"].startswith(expected), binding)
        # A source file named builtins cannot substitute a runtime object
        # for the interpreter-owned metadata.
        self.root.joinpath("builtins.py").write_text(
            "raise RuntimeError('must not import workspace builtins')\n", encoding="utf-8")
        self.assertIn(".upper", self.candidates(prefix + '(.upp¦ (str 42))'))

    def test_python_imported_names_and_module_access_without_execution(self):
        self.root.joinpath("helper.py").write_text(
            'from pathlib import Path\nPath(__file__).with_suffix(".ran").touch()\n'
            'def add_one(value: int) -> int:\n    """Adds one."""\n    return value + 1\n',
            encoding="utf-8",
        )
        items = self.candidates(
            "(import (scheme base) (prefix helper py-))\n(py-ad¦"
        )
        self.assertEqual(set(items), {"py-add-one"})
        self.assertEqual(items["py-add-one"]["kind"], 3)
        self.assertEqual(items["py-add-one"]["detail"], "add_one(value: int) -> int")
        self.assertIn("Adds one.", items["py-add-one"]["documentation"]["value"])
        items = self.candidates(
            "(import (scheme base) (ocotillo python))\n(helper..add_¦"
        )
        self.assertEqual(set(items), {"helper..add_one"})
        self.assertFalse(self.root.joinpath("helper.ran").exists())
        self.assertIn("math..floor", self.candidates(
            "(import (scheme base) (ocotillo python))\n(math..fl¦"
        ))
        self.assertFalse(self.candidates("(import (scheme base))\n(math..fl¦"))

    def test_python_class_namespaces_inheritance_and_reexports(self):
        self.root.joinpath("helper.py").write_text(
            '''from pathlib import Path
Path(__file__).with_suffix(".ran").touch()
class Root:
    @classmethod
    def inherited(cls, value: int = 2) -> int:
        """An inherited method."""
        return value
class Left(Root):
    pass
class Right(Root):
    def selected(self):
        return 1
class Widget(Left, Right):
    """A widget."""
    setting: int = 1
    def __init__(self, value: int = 1):
        self.value = value
    @classmethod
    def build(cls, value: int):
        return cls(value)
    @staticmethod
    def static(value):
        return value
    @property
    def property_name(self):
        return self.value
    @property_name.setter
    def property_name(self, value):
        self.value = value
    class Nested:
        def leaf(self, x):
            return x
__all__ = ["Widget"]
''', encoding="utf-8",
        )
        self.root.joinpath("api.py").write_text(
            "from helper import *\n", encoding="utf-8",
        )
        self.root.joinpath("explicit.py").write_text(
            "from helper import Widget as Public\n", encoding="utf-8",
        )
        prefix = "(import (scheme base) (ocotillo python))\n"
        items = self.candidates(prefix + "(api..Widget.bu¦")
        self.assertEqual(set(items), {"api..Widget.build"})
        self.assertEqual(items["api..Widget.build"]["detail"], "Widget.build(value: int)")
        self.assertEqual(items["api..Widget.build"]["kind"], 3)
        items = self.candidates(prefix + "(explicit..Public.inh¦")
        self.assertEqual(set(items), {"explicit..Public.inherited"})
        self.assertIn("Root.inherited(value: int", items["explicit..Public.inherited"]["detail"])
        self.assertIn("An inherited method.", items["explicit..Public.inherited"]["documentation"]["value"])
        self.assertIn("api..Widget.selected", self.candidates(prefix + "(api..Widget.sel¦"))
        self.assertIn("api..Widget.static", self.candidates(prefix + "(api..Widget.sta¦"))
        self.assertEqual(
            self.candidates(prefix + "(api..Widget.property_n¦")["api..Widget.property_name"]["kind"], 6)
        self.assertEqual(
            self.candidates(prefix + "(api..Widget.Nested.le¦")["api..Widget.Nested.leaf"]["kind"], 3)
        self.assertEqual(self.candidates(prefix + "(api..Widget.set¦")["api..Widget.setting"]["kind"], 6)
        self.assertFalse(self.candidates(prefix + "(api..Widget.value.¦"))
        items = self.candidates(prefix + "(helper..Wid¦")
        self.assertEqual(items["helper..Widget"]["kind"], 7)
        self.assertTrue(items["helper..Widget"]["detail"].startswith("Widget(value: int"))
        result = analyze({"path": str(self.path), "text": prefix + "(api..Widget.build 1)"})
        event = next(event for event in result["occurrences"] if event["name"] == "api..Widget.build")
        binding = result["bindings"][event["binding"]]
        self.assertEqual(binding["status"], "resolved")
        self.assertEqual(binding["definition"]["uri"], self.root.joinpath("helper.py").as_uri())
        definition = binding["definition"]["range"]
        lines = self.root.joinpath("helper.py").read_text().splitlines()
        self.assertEqual(lines[definition["start"]["line"]][definition["start"]["character"]:
                         definition["end"]["character"]], "build")
        self.assertFalse(self.root.joinpath("helper.ran").exists())

    def test_unknown_bases_and_alias_cycles_do_not_invent_members(self):
        self.root.joinpath("helper.py").write_text(
            "class Base:\n    def inherited(self): pass\n"
            "class Unknown(Base, factory()):\n    def direct(self): pass\n",
            encoding="utf-8",
        )
        self.root.joinpath("left.py").write_text("from right import Loop\n", encoding="utf-8")
        self.root.joinpath("right.py").write_text("from left import Loop\n", encoding="utf-8")
        prefix = "(import (scheme base) (ocotillo python))\n"
        self.assertIn("helper..Unknown.direct", self.candidates(prefix + "(helper..Unknown.di¦"))
        self.assertFalse(self.candidates(prefix + "(helper..Unknown.inh¦"))
        self.assertFalse(self.candidates(prefix + "(left..Loop.x¦"))

    def test_pathlib_classmethod(self):
        prefix = "(import (scheme base) (ocotillo python))\n"
        items = self.candidates(prefix + "(pathlib..Path.cw¦")
        self.assertIn("pathlib..Path.cwd", items)
        self.assertTrue(items["pathlib..Path.cwd"]["detail"].endswith("cwd()"))

    def test_literal_receiver_methods(self):
        prefix = "(import (scheme base) (ocotillo python))\n"
        items = self.candidates(prefix + '(.upp¦ "hello")')
        self.assertEqual(set(items), {".upper"})
        self.assertEqual(items[".upper"]["detail"], "str.upper()")
        self.assertEqual(items[".upper"]["kind"], 3)
        self.assertIn(".bit_length", self.candidates(prefix + "(.bit_l¦ 42)"))
        result = analyze({"path": str(self.path), "text": prefix + '(.upper "hello")'})
        event = next(event for event in result["occurrences"] if event["name"] == ".upper")
        binding = result["bindings"][event["binding"]]
        self.assertEqual(binding["status"], "resolved")
        self.assertEqual(binding["signature"], "str.upper()")
        self.assertIn("uppercase", binding["documentation"].lower())
        self.assertEqual(sum(event["name"] == ".upper" for event in result["occurrences"]), 1)
        self.assertFalse(self.candidates(prefix + '(.upp¦ unknown)'))
        self.assertFalse(self.candidates(prefix + '(.upp¦)'))
        self.assertFalse(self.candidates(prefix + '(.upp¦ \'symbol)'))
        self.assertFalse(self.candidates(prefix + "'(.upp¦ \"hello\")"))
        self.assertFalse(self.candidates("(import (scheme base))\n" + '(.upp¦ "hello")'))

    def test_constructor_receiver_and_inherited_methods(self):
        module = self.root.joinpath("helper.py")
        module.write_text(
            'from pathlib import Path\nPath(__file__).with_suffix(".ran").touch()\n'
            'class Base:\n'
            '    def read_text(self, encoding: str = "utf-8") -> str:\n'
            '        """Read text."""\n'
            '        return ""\n'
            '    @classmethod\n    def build(cls, value): return cls()\n'
            '    @staticmethod\n    def scale(value): return value\n'
            '    @property\n    def data(self): return ""\n'
            'class Widget(Base): pass\n',
            encoding="utf-8",
        )
        self.root.joinpath("api.py").write_text(
            "from helper import Widget as Public\n", encoding="utf-8",
        )
        prefix = "(import (scheme base) (ocotillo python))\n"
        items = self.candidates(prefix + "(.read_t¦ (api..Public))")
        self.assertEqual(set(items), {".read_text"})
        self.assertEqual(items[".read_text"]["detail"],
                         "Base.read_text(encoding: str='utf-8') -> str")
        self.assertEqual(items[".read_text"]["documentation"]["value"], "Read text.")
        self.assertEqual(self.candidates(prefix + "(.bui¦ (api..Public))")[".build"]["detail"],
                         "Base.build(value)")
        self.assertEqual(self.candidates(prefix + "(.sca¦ (api..Public))")[".scale"]["detail"],
                         "Base.scale(value)")
        self.assertFalse(self.candidates(prefix + "(.dat¦ (api..Public))"))
        self.assertFalse(self.candidates(prefix + "(.read_t¦ (unknown))"))
        self.assertIn(".read_text", self.candidates(prefix + '(.read_t¦ (pathlib..Path "."))'))
        self.assertIn(".upper", self.candidates(prefix + '(.upp¦ (builtins..str 42))'))
        result = analyze({"path": str(self.path),
                          "text": prefix + "(.read_text (api..Public))"})
        event = next(event for event in result["occurrences"] if event["name"] == ".read_text")
        binding = result["bindings"][event["binding"]]
        self.assertEqual(binding["definition"]["uri"], module.as_uri())
        self.assertEqual(binding["definition"]["range"]["start"], {"line": 3, "character": 8})
        self.assertFalse(module.with_suffix(".ran").exists())

    def test_receiver_inference_for_globals_and_lexical_bindings(self):
        prefix = "(import (scheme base) (ocotillo python))\n"
        self.assertIn(".read_text", self.candidates(prefix +
            '(define path (pathlib..Path "README.md"))\n(.read_t¦ path)'))
        self.assertIn(".upper", self.candidates(prefix +
            '(define text "hello")\n(define alias text)\n(.upp¦ alias)'))
        self.assertIn(".read_text", self.candidates(prefix +
            '(import (only pathlib Path))\n(define p (Path "."))\n(.read_t¦ p)'))
        self.assertIn(".upper", self.candidates(prefix +
            '(let ((text "hello")) (.upp¦ text))'))
        self.assertIn(".upper", self.candidates(prefix +
            '(let* ((text "hello") (alias text)) (.upp¦ alias))'))
        self.assertIn(".upper", self.candidates(prefix +
            '(define (f) (define text "hello") (.upp¦ text))'))
        self.assertIn(".upper", self.candidates(prefix +
            '(let ((text "hello")) (lambda () (.upp¦ text)))'))
        self.assertIn(".upper", self.candidates(prefix +
            '(define text "hello")\n(.upp¦ text'))
        self.assertFalse(self.candidates(prefix +
            '(define text "hello")\n(let ((text 42)) (.upp¦ text))'))
        self.assertIn(".bit_length", self.candidates(prefix +
            '(define text "hello")\n(let ((text 42)) (.bit_l¦ text))'))
        self.assertFalse(self.candidates(prefix +
            '(let ((text "hello") (alias text)) (.upp¦ alias))'))
        self.assertFalse(self.candidates(prefix +
            '(define text "hello")\n(define (f text) (.upp¦ text))'))
        self.assertFalse(self.candidates(prefix +
            '(.upp¦ text)\n(define text "hello")'))
        result = analyze({"path": str(self.path), "text": prefix +
                          '(define path (pathlib..Path "."))\n(.read_text path)'})
        event = next(event for event in result["occurrences"] if event["name"] == ".read_text")
        binding = result["bindings"][event["binding"]]
        self.assertEqual(binding["status"], "resolved")
        self.assertIsNotNone(binding["definition"])

    def test_receiver_inference_invalidates_mutated_and_redefined_bindings(self):
        prefix = "(import (scheme base) (ocotillo python))\n"
        for body in (
            '(define text "hello")\n(.upp¦ text)\n(set! text 1)',
            '(define text "hello")\n(.upp¦ text)\n(define text 1)',
            '(define text "hello")\n(define alias text)\n(set! text 1)\n(.upp¦ alias)',
            '(define text "hello")\n(define (mutate) (set! text 1))\n(.upp¦ text)',
            '(let ((text "hello")) (.upp¦ text) (set! text 1))',
            '(let ((text "hello")) (lambda () (set! text 1)) (.upp¦ text))',
            '(let ((text "hello")) (let ((alias text)) (set! text 1) (.upp¦ alias)))',
            '(define (f text) (.upp¦ text))',
            '(define text "hello")\n(.upp¦ text)\n"unfinished',
            '(define text "hello")\n(.upp¦ text)\n(import (missing lib))',
        ):
            with self.subTest(body=body):
                self.assertFalse(self.candidates(prefix + body))
        # An unrelated local with the same spelling cannot invalidate the
        # compiler identity of the outer variable.
        self.assertIn(".upper", self.candidates(prefix +
            '(let ((text "hello")) (let ((text 1)) (set! text 2)) (.upp¦ text))'))

    def test_no_completion_in_non_expression_data_and_binding_names(self):
        prefix = "(import (scheme base) (ocotillo futures))\n"
        for expression in (
            "; tou¦", "#| tou¦ |#", '"tou¦"', "'tou¦", "'(tou¦)",
            "#; (tou¦)", "(let ((tou¦ 1)) 2)", "(define tou¦ 1)",
            "(define (tou¦ x) x)", "(let ((|tou¦| 1)) 2)",
            "(define-syntax opaque (lambda (x) x))\n(opaque tou¦)",
        ):
            with self.subTest(expression=expression):
                self.assertFalse(self.candidates(prefix + expression))

    def test_original_token_range_includes_suffix_and_utf16_offsets(self):
        items = self.candidates(
            '(import (scheme base) (ocotillo futures))\n(list "😀" tou¦ch)'
        )
        self.assertEqual(set(items), {"touch"})
        self.assertEqual(items["touch"]["textEdit"], {
            "range": {"start": {"line": 1, "character": 11},
                      "end": {"line": 1, "character": 16}},
            "newText": "touch",
        })

    def test_empty_prefix_is_bounded_and_existing_reader_still_rejects_eof(self):
        text, position = marked("(import (scheme base))\n(¦")
        result = complete({"path": str(self.path), "text": text,
                           "completion": position}, source_cache=self.cache)
        self.assertGreater(len(result["completion"]["items"]), 0)
        self.assertLessEqual(len(result["completion"]["items"]), 200)
        self.assertTrue(result["completion"]["isIncomplete"])
        for reader in (SourceReader, SyntaxSourceReader):
            with self.assertRaises(IncompleteInput):
                list(reader("(unfinished"))


class LSPCompletionTests(unittest.TestCase):
    def test_stdio_completion_and_hover_keep_separate_snapshots(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            uri = (root / "main.scm").as_uri()
            client = Client(root)
            try:
                response = client.request("initialize", {"capabilities": {}})
                self.assertIn("completionProvider", response["capabilities"])
                client.notify("initialized", {})
                source, position = marked(
                    "(import (scheme base) (ocotillo futures))\n(tou¦"
                )
                client.notify("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "languageId": "scheme", "version": 1, "text": source,
                }})
                params = {"textDocument": {"uri": uri}, "position": position}
                result = client.request("textDocument/completion", params)
                self.assertEqual([item["label"] for item in result["items"]], ["touch"])
                source = source + "ch 1)"
                client.notify("textDocument/didChange", {
                    "textDocument": {"uri": uri, "version": 2},
                    "contentChanges": [{"text": source}],
                })
                hover = client.request("textDocument/hover", {
                    "textDocument": {"uri": uri},
                    "position": {"line": 1, "character": 2},
                })
                self.assertIn("timeout thunk", hover["contents"]["value"])
                self.assertNotIn("ocotillo-completion-probe", hover["contents"]["value"])
            finally:
                client.close()

    def test_stdio_builtin_completion_hover_and_method_signature(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            uri = (root / "main.scm").as_uri()
            client = Client(root)
            try:
                client.request("initialize", {"rootUri": root.as_uri(), "capabilities": {}})
                client.notify("initialized", {})
                prefix = "(import (scheme base) (ocotillo python))\n"
                source, position = marked(prefix + "(dic¦)")
                client.notify("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "languageId": "scheme", "version": 1, "text": source,
                }})
                result = client.request("textDocument/completion", {
                    "textDocument": {"uri": uri}, "position": position,
                })
                self.assertIn("dict", {item["label"] for item in result["items"]})
                source, position = marked(prefix + '(define d (dict))\n(.get d ¦"key")')
                client.notify("textDocument/didChange", {
                    "textDocument": {"uri": uri, "version": 2},
                    "contentChanges": [{"text": source}],
                })
                signature = client.request("textDocument/signatureHelp", {
                    "textDocument": {"uri": uri}, "position": position,
                })
                self.assertIn("dict.get", signature["signatures"][0]["label"])
                self.assertEqual(signature["activeParameter"], 0)
                hover = client.request("textDocument/hover", {
                    "textDocument": {"uri": uri}, "position": {"line": 2, "character": 2},
                })
                self.assertIn("dict.get", hover["contents"]["value"])
            finally:
                client.close()

    def test_growing_ordinary_prefix_reuses_complete_probe(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            uri = Path(path).as_uri()
            server = Server()
            self.addCleanup(server.close)
            prefix = ("(import (scheme base))\n"
                      "(define (foo-one x) x)\n(define (foo-two x) x)\n")
            source, pos = marked(prefix + "(foo¦ 1)")
            server.put(path, uri, source, 1)
            first = server.completion(path, pos)
            self.assertFalse(first["isIncomplete"])
            self.assertEqual([item["label"] for item in first["items"]], ["foo-one", "foo-two"])
            requests = server.worker.requests
            for version, token in enumerate(("foo-o", "foo-on", "foo-t"), 2):
                source, pos = marked(prefix + f"({token}¦ 1)")
                server.put(path, uri, source, version)
                actual = server.completion(path, pos)
                expected = complete({"path": path, "text": source,
                                     "completion": pos})["completion"]
                self.assertEqual(actual, expected)
                self.assertEqual(server.worker.requests, requests)
            source, pos = marked(prefix.replace("foo-two", "foo-three") + "(foo-t¦ 1)")
            server.put(path, uri, source, 5)
            self.assertEqual([item["label"] for item in server.completion(path, pos)["items"]],
                             ["foo-three"])
            self.assertEqual(server.worker.requests, requests + 1)

    def test_partial_probe_cannot_supply_prefix_reuse(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            uri = Path(path).as_uri()
            server = Server()
            self.addCleanup(server.close)
            prefix = "(import (scheme base) (ocotillo futures))\n"
            source, pos = marked(prefix + "(to¦")
            server.put(path, uri, source, 1)
            self.assertTrue(server.completion(path, pos)["isIncomplete"])
            requests = server.worker.requests
            source, pos = marked(prefix + "(tou¦")
            server.put(path, uri, source, 2)
            self.assertEqual([item["label"] for item in server.completion(path, pos)["items"]],
                             ["touch"])
            self.assertEqual(server.worker.requests, requests + 1)

    def test_completion_cache_reuses_worker_result_and_invalidates_on_edit(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory).resolve() / "main.scm")
            server = Server()
            try:
                uri = Path(path).as_uri()
                source, position = marked("(import (scheme base) (ocotillo futures))\n(tou¦")
                server.put(path, uri, source, 1)
                result = server.completion(path, position)
                requests = server.worker.requests
                self.assertIs(result, server.completion(path, position))
                self.assertEqual(server.worker.requests, requests)
                new, pos = marked("(import (scheme base))\n(tou¦")
                server.put(path, uri, new, 2)
                self.assertFalse(server.completion(path, pos)["items"])
                self.assertEqual(server.worker.requests, requests + 1)
            finally:
                server.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
