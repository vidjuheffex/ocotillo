"""Static Python stub discovery, overloads and real editor requests."""

from __future__ import annotations

import sys
import unittest
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lsp_client import Client, cursor, marked
from ocotillo.lang.completion import complete
from ocotillo.lang.dependency_cache import DependencyCache
from ocotillo.lang.python_sources import PythonSources, module_source
from ocotillo.lang.source_cache import SourceCache, file_stamp
from ocotillo.lsp.server import Server
from ocotillo.lsp.worker import analyze


PREFIX = "(import (scheme base) (ocotillo python))\n"
STUB = """from typing import overload as ov, Final
from pathlib import Path
Path(__file__).with_suffix(".ran").touch()

@ov
def convert(value: int) -> int: ...
@ov
def convert(value: str, radix: int = ...) -> str: ...

class Base:
    @ov
    def move(self, value: int) -> None: ...
    @ov
    def move(self, x: float, y: float) -> None: ...
    moveAlias = move

class Engine(Base):
    @ov
    def __init__(self) -> None: ...
    @ov
    def __init__(self, size: int) -> None: ...
    @staticmethod
    def create(name: str) -> Engine: ...
    @property
    def speed(self) -> float: ...

EngineAlias = Engine
MAX_SIZE: Final[int]
"""


class PythonStubTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        self.site = self.root / "site"
        self.site.mkdir()

    def write(self, path, content):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def stubs(self):
        self.write("native" + EXTENSION_SUFFIXES[0], "not an importable binary")
        self.write("native.py", "raise RuntimeError('implementation must not run')\n")
        return self.write("native.pyi", STUB)

    def test_adjacent_stub_precedes_native_and_python_source(self):
        stub = self.stubs()
        python = PythonSources(self.path)
        self.assertEqual(python.locate("native"), stub)
        table, public = python.module("native")
        self.assertIn("EngineAlias", public)
        self.assertIn("MAX_SIZE", public)
        self.assertNotIn("ov", public)
        self.assertNotIn("Final", public)
        self.assertNotIn("Path", public)
        self.assertEqual(table["convert"].overloads, (
            "convert(value: int) -> int",
            "convert(value: str, radix: int=...) -> str",
        ))
        self.assertEqual(table["convert"].definition.file, str(stub))
        self.assertEqual(table["Engine"].overloads, ("Engine()", "Engine(size: int)"))
        receiver = python.constructor_type("native", "EngineAlias")
        self.assertIs(receiver, table["Engine"])
        self.assertEqual(python.receiver_method(receiver, "moveAlias").overloads, (
            "Base.move(value: int) -> None",
            "Base.move(x: float, y: float) -> None",
        ))
        self.assertIsNone(python.receiver_method(receiver, "speed"))
        self.assertFalse(stub.with_suffix(".ran").exists())

    def test_stub_package_resolution_precedence_and_partial_fallback(self):
        runtime = self.write("site/device/__init__.py", "runtime = True\n")
        self.write("site/device/core" + EXTENSION_SUFFIXES[0], "not an importable binary")
        fallback = self.write("site/device/extra.py", "def fallback(): pass\n")
        init = self.write("site/device-stubs/__init__.pyi", "from .core import Engine as Engine\n")
        stub = self.write("site/device-stubs/core.pyi", STUB)
        roots = (self.root, self.site)
        self.assertEqual(module_source("device", roots), init)
        self.assertEqual(module_source("device.core", roots), stub)
        self.assertIsNone(module_source("device.extra", roots))
        self.write("site/device-stubs/py.typed", "partial\n")
        self.assertEqual(module_source("device.extra", roots), fallback)
        with patch.object(sys, "path", [str(self.site), *sys.path]):
            python = PythonSources(self.path)
            self.assertEqual(python.constructor_type("device", "Engine").definition.file, str(stub))
            self.assertIn("Engine", python.module("device")[1])
        # A workspace package shadows an installed stub package.
        local = self.write("device/__init__.py", "local = True\n")
        self.assertEqual(module_source("device", roots), local)
        self.assertIsNone(module_source("device.core", roots))
        self.assertTrue(runtime.exists())

    def test_stub_namespace_can_merge_and_missing_native_stays_unknown(self):
        first = self.write("site/ns-stubs/first.pyi", "first: int\n")
        second = self.write("other/ns-stubs/second.pyi", "second: str\n")
        inline = self.write("other/ns/third.py", "third = 3\n")
        roots = (self.root, self.site, self.root / "other")
        self.assertEqual(module_source("ns.first", roots), first)
        self.assertEqual(module_source("ns.second", roots), second)
        self.assertEqual(module_source("ns.third", roots), inline)
        self.write("hidden" + EXTENSION_SUFFIXES[0], "not an importable binary")
        self.write("site/hidden.py", "def wrong_api(): pass\n")
        self.assertIsNone(module_source("hidden", roots))
        result = analyze({"path": str(self.path), "text": PREFIX + "(hidden..wrong_api)"})
        binding = next(b for b in result["bindings"] if b["name"] == "wrong_api")
        self.assertEqual(binding["status"], "unresolved")
        self.assertIsNone(binding["signature"])

    def test_stub_reexports_without_all_and_stub_only_module_discovery(self):
        init = self.write("device-stubs/__init__.pyi", "from typing import Final\nfrom .core import *\n")
        self.write("device-stubs/core/__init__.pyi", "from ._engine import *\n")
        stub = self.write("device-stubs/core/_engine.pyi", STUB)
        python = PythonSources(self.path)
        table, public = python.module("device")
        self.assertIn("Engine", public)
        self.assertIn("convert", public)
        self.assertNotIn("Final", public)
        self.assertNotIn("Path", public)
        self.assertNotIn("ov", public)
        self.assertEqual(python.constructor_type("device", "EngineAlias").definition.file, str(stub))
        self.assertEqual(python.locate("device"), init)
        text, pos = marked("(import (scheme base) dev¦)")
        items = complete({"path": str(self.path), "text": text, "completion": pos})["completion"]["items"]
        self.assertIn("device", {item["label"] for item in items})
        text, pos = marked(PREFIX + "(device..Eng¦ 1)")
        items = complete({"path": str(self.path), "text": text, "completion": pos})["completion"]["items"]
        self.assertIn("device..Engine", {item["label"] for item in items})
        self.assertFalse(stub.with_suffix(".ran").exists())

    def test_real_stdio_stub_navigation_signature_and_receiver_completion(self):
        stub = self.stubs()
        client = Client(self.root)
        self.addCleanup(client.close)
        client.request("initialize", {"capabilities": {}})
        client.notify("initialized", {})
        source = (PREFIX + '(define engine (native..EngineAlias 2))\n'
                  '(native..convert "a" 16)\n'
                  '(.moveAlias engine 1 2)\n')
        uri = self.path.as_uri()
        client.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": 1, "text": source,
        }})

        def query(method, anchor, token):
            return client.request("textDocument/" + method, {
                "textDocument": {"uri": uri}, "position": cursor(source, anchor, token),
            })

        anchor = '(native..convert "a" 16)'
        hover = query("hover", anchor, "native..convert")
        self.assertIn("convert(value: int)", hover["contents"]["value"])
        self.assertIn("radix: int", hover["contents"]["value"])
        definitions = query("definition", anchor, "native..convert")
        self.assertEqual(len(definitions), 2)
        self.assertTrue(all(item["uri"] == stub.as_uri() for item in definitions))
        signature = query("signatureHelp", anchor, "16")
        self.assertEqual(len(signature["signatures"]), 2)
        self.assertEqual(signature["activeSignature"], 1)
        self.assertEqual(signature["activeParameter"], 1)
        method = query("signatureHelp", "(.moveAlias engine 1 2)", "2")
        self.assertEqual(len(method["signatures"]), 2)
        self.assertEqual(method["activeSignature"], 1)
        self.assertEqual(method["activeParameter"], 1)
        text, pos = marked(source + "(.moveA¦ engine 1 2)\n")
        client.notify("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 2},
            "contentChanges": [{"text": text}],
        })
        completion = client.request("textDocument/completion", {
            "textDocument": {"uri": uri}, "position": pos,
        })
        item, = [item for item in completion["items"] if item["label"] == ".moveAlias"]
        self.assertIn("overloads", item["detail"])
        self.assertFalse(stub.with_suffix(".ran").exists())

    def test_new_stub_and_changed_stub_invalidate_existing_snapshots(self):
        self.write("native.py", "def convert(x): return x\n")
        server = Server()
        self.addCleanup(server.close)
        path = str(self.path)
        source = PREFIX + "(native..convert 1)\n"
        server.put(path, self.path.as_uri(), source, 1)
        before = server.snapshot(path)
        stub = self.write("native.pyi", "def convert(x: int) -> str: ...\n")
        self.assertFalse(before.fresh())
        pos = cursor(source, "(native..convert 1)", "1")
        sig = server.editor_query(path, pos, "signatureHelp")
        self.assertEqual(sig["signatures"][0]["label"], "convert(x: int) -> str")
        before = server.snapshot(path)
        stub.write_text("def convert(x: int, y: int = ...) -> str: ...\n", encoding="utf-8")
        self.assertFalse(before.fresh())
        sig = server.editor_query(path, pos, "signatureHelp")
        self.assertIn("y: int", sig["signatures"][0]["label"])

    def test_dependency_cache_reconstructs_overload_metadata(self):
        stub = self.stubs()
        self.write("wrapped.sld", "(define-library (wrapped) (export convert) "
                   "(import (scheme base) (only native convert)))")
        text = "(import (scheme base) (wrapped))\n(convert 1)\n"
        req = {"path": str(self.path), "text": text}
        cache, reads = DependencyCache(), SourceCache()
        cold = analyze(req, reads, cache)
        self.assertIsNotNone(cache.template)
        req["text"] = text.replace("convert 1", "convert 2")
        warm = analyze(req, reads, cache)
        self.assertEqual(cache.hits, 1)
        self.assertEqual(warm, analyze(req))
        self.assertTrue(any(b.get("overloads") for b in cold["bindings"]))
        self.assertFalse(stub.with_suffix(".ran").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
