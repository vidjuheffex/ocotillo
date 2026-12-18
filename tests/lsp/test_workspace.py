"""Real stdio workspace references and safe, verified Scheme rename."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lsp_client import Client, cursor
from ocotillo.lsp.server import edit_offset
from ocotillo.lsp.workspace import WorkspaceCache


LIBRARY = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (begin (define (greet name) (string-append "hi " name))))
"""
REEXPORT = """(define-library (demo public)
  (export greet)
  (import (only (demo words) greet)))
"""
PROGRAM = """(import (scheme base) (demo public))
(greet "World")
(let ((greet 7)) greet)
"""


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.entry = self.root / "main.scm"
        self.write("pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["."]\n')
        self.lib = self.write("demo/words.sld", LIBRARY)
        self.reexport = self.write("demo/public.sld", REEXPORT)
        self.entry.write_text(PROGRAM, encoding="utf-8")
        self.client = Client(self.root)
        self.addCleanup(self.client.close)
        result = self.client.request("initialize", {
            "rootUri": self.root.as_uri(),
            "capabilities": {"workspace": {"workspaceEdit": {"documentChanges": True}}},
        })
        self.assertTrue(result["capabilities"]["renameProvider"]["prepareProvider"])
        self.client.notify("initialized", {})
        self.open(self.entry, PROGRAM)

    def write(self, name, source):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def open(self, path, text, version=1):
        self.client.notify("textDocument/didOpen", {"textDocument": {
            "uri": path.as_uri(), "languageId": "scheme", "version": version, "text": text,
        }})

    def change(self, path, text, version=2):
        self.client.notify("textDocument/didChange", {
            "textDocument": {"uri": path.as_uri(), "version": version},
            "contentChanges": [{"text": text}],
        })

    def query(self, method, source=PROGRAM, anchor='(greet "World")',
              token="greet", path=None, **extra):
        return self.client.request("textDocument/" + method, {
            "textDocument": {"uri": (path or self.entry).as_uri()},
            "position": cursor(source, anchor, token), **extra,
        })

    def refs(self, **kwargs):
        return self.query("references", context={"includeDeclaration": True}, **kwargs)

    def test_references_follow_reexports_and_exclude_shadowed_names(self):
        other = self.write("other.scm", "(import (scheme base) (demo words))\n(greet \"Other\")")
        refs = self.refs()
        self.assertEqual({item["uri"] for item in refs},
                         {self.entry.as_uri(), self.lib.as_uri(), self.reexport.as_uri(), other.as_uri()})
        self.assertEqual({item["range"]["start"]["line"] for item in refs
                          if item["uri"] == self.entry.as_uri()}, {1})
        self.assertEqual(len([item for item in refs if item["uri"] == self.lib.as_uri()]), 2)
        self.assertEqual(len([item for item in refs if item["uri"] == self.reexport.as_uri()]), 2)

    def test_rename_across_library_reexport_and_overlay_with_utf16(self):
        other = self.write("other.scm", "(import (scheme base) (demo words))\n1")
        overlay = '(import (scheme base) (demo words))\n(list "😀" (greet "Other"))'
        self.open(other, overlay, 4)
        prepare = self.query("prepareRename")
        self.assertEqual(prepare["placeholder"], "greet")
        result = self.query("rename", newName="welcome")
        documents = {doc["textDocument"]["uri"]: doc for doc in result["documentChanges"]}
        self.assertEqual(set(documents), {self.entry.as_uri(), self.lib.as_uri(),
                                          self.reexport.as_uri(), other.as_uri()})
        self.assertEqual(documents[other.as_uri()]["textDocument"]["version"], 4)
        self.assertIsNone(documents[self.lib.as_uri()]["textDocument"]["version"])
        edit, = documents[other.as_uri()]["edits"]
        # (list "😀" ( starts with 12 UTF-16 code units.
        self.assertEqual(edit["range"]["start"], {"line": 1, "character": 12})
        texts = {self.entry.as_uri(): PROGRAM, self.lib.as_uri(): LIBRARY,
                 self.reexport.as_uri(): REEXPORT, other.as_uri(): overlay}
        for uri, document in documents.items():
            text = texts[uri]
            edits = sorted(document["edits"], key=lambda edit: edit_offset(
                text, edit["range"]["start"]), reverse=True)
            for edit in edits:
                start = edit_offset(text, edit["range"]["start"])
                end = edit_offset(text, edit["range"]["end"])
                self.assertEqual(text[start:end], "greet")
                text = text[:start] + edit["newText"] + text[end:]
            texts[uri] = text
        self.assertIn('(welcome "World")', texts[self.entry.as_uri()])
        self.assertIn("(let ((greet 7)) greet)", texts[self.entry.as_uri()])
        self.assertIn("(only (demo words) welcome)", texts[self.reexport.as_uri()])
        self.assertIn("(export welcome)", texts[self.lib.as_uri()])
        self.assertEqual(self.lib.read_text(encoding="utf-8"), LIBRARY)

    def test_local_rename_rejects_capture_and_keeps_shadowing(self):
        source = "(import (scheme base))\n(let ((x 1) (y 2)) (list x y (let ((x 3)) x)))\n"
        self.change(self.entry, source)
        result = self.query("rename", source, "(list x y", "x", newName="outer")
        edits = result["documentChanges"][0]["edits"]
        self.assertEqual(len(edits), 2)
        with self.assertRaises(AssertionError):
            self.query("rename", source, "(list x y", "x", newName="y")

    def test_transformed_imports_are_found_but_refused_for_rename(self):
        other = self.write("other.scm", """(import (scheme base)
  (prefix (demo words) p:)
  (rename (demo words) (greet hello)))
(p:greet "P")
(hello "H")
""")
        refs = self.refs()
        self.assertEqual(len([item for item in refs if item["uri"] == other.as_uri()]), 4)
        with self.assertRaises(AssertionError):
            self.query("prepareRename")
        with self.assertRaises(AssertionError):
            self.query("rename", newName="welcome")

    def test_disk_and_unsaved_overlay_invalidate_the_index(self):
        old = self.refs()
        other = self.write("other.scm", "(import (scheme base) (demo words))\n(greet \"New\")")
        self.assertGreater(len(self.refs()), len(old))
        self.open(other, "(import (scheme base))\n(define (greet x) x)\n(greet 1)")
        self.assertEqual(self.refs(), old)
        self.client.notify("textDocument/didClose", {"textDocument": {"uri": other.as_uri()}})
        self.assertGreater(len(self.refs()), len(old))
        other.unlink()
        self.assertEqual(self.refs(), old)

    def test_include_owner_and_macro_ambiguity(self):
        source = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (include "body.scm"))
"""
        self.lib.write_text(source, encoding="utf-8")
        body = self.write("demo/body.scm", "(define (greet name) name)")
        refs = self.refs()
        self.assertIn(body.as_uri(), {item["uri"] for item in refs})
        result = self.query("rename", newName="welcome")
        self.assertIn(body.as_uri(), {doc["textDocument"]["uri"] for doc in result["documentChanges"]})
        self.lib.write_text(LIBRARY, encoding="utf-8")
        body.unlink()
        source = PROGRAM + "(define-syntax unused (syntax-rules () ((_ x) (greet x))))\n"
        self.change(self.entry, source)
        with self.assertRaises(AssertionError):
            self.query("rename", source, newName="welcome")

    def test_rename_refuses_collision_with_unused_import(self):
        self.write("demo/unused.sld", """(define-library (demo unused)
  (export welcome)
  (import (scheme base))
  (begin (define welcome 0)))
""")
        source = PROGRAM.replace("(demo public))", "(demo public) (demo unused))")
        self.change(self.entry, source)
        with self.assertRaisesRegex(AssertionError, "collides"):
            self.query("rename", source, newName="welcome")

    def test_writes_and_reads_rename_together(self):
        source = "(import (scheme base))\n(define counter 1)\n(set! counter (+ counter 1))\n"
        self.change(self.entry, source)
        result = self.query("rename", source, "(set! counter", "counter", newName="total")
        self.assertEqual(len(result["documentChanges"]), 1)
        self.assertEqual(len(result["documentChanges"][0]["edits"]), 3)

    def test_generated_procedures_sharing_a_field_have_separate_references(self):
        source = """(import (scheme base) (ocotillo classes))
(define-class (box item) (<root>) (ivars (public value item)))
(define b (make-box 1))
(box-value-set! b 2)
(box-value b)
(box-value b)
"""
        self.change(self.entry, source)
        anchor = "(box-value b)\n(box-value b)"
        refs = self.refs(source=source, anchor=anchor, token="box-value")
        self.assertEqual({ref["range"]["start"]["line"] for ref in refs}, {1, 4, 5})
        with self.assertRaises(AssertionError):
            self.query("prepareRename", source, anchor, "box-value")

    def test_unknown_python_receivers_do_not_merge_by_method_spelling(self):
        self.write("other.scm", "(import (scheme base) (ocotillo python))\n(define (f obj) (.unknown obj))")
        source = "(import (scheme base) (ocotillo python))\n(define (g obj) (.unknown obj))"
        self.change(self.entry, source)
        refs = self.refs(source=source, anchor="(.unknown obj)", token=".unknown")
        self.assertEqual({item["uri"] for item in refs}, {self.entry.as_uri()})

    def test_external_declaration_cannot_be_renamed(self):
        source = "(import (scheme base))\n(car '(1 2))"
        self.change(self.entry, source)
        with self.assertRaises(AssertionError):
            self.query("prepareRename", source, "(car ", "car")

    def test_workspace_with_more_than_128_sources(self):
        # Match the scale of a real project, including included and data files.
        for i in range(192):
            self.write(f"fixtures/data-{i}.scm", f"({i} 1 2)\n")
        other = self.write("tests/consumer.scm",
                           "(import (scheme base) (rename (demo words) (greet hi)))\n(hi 1)")
        refs = self.refs()
        self.assertIn(other.as_uri(), {item["uri"] for item in refs})
        self.assertIn(self.lib.as_uri(), {item["uri"] for item in refs})

    def test_local_and_private_reference_queries_do_not_expand_unrelated_entries(self):
        # These are actual standalone programs, not just data files.
        for i in range(192):
            self.write(f"tests/test-{i}.scm", "(import (scheme base))\n(+ 1 2)\n")
        source = "(import (scheme base))\n(let ((number 1)) (+ number 2))\n"
        cache = WorkspaceCache()

        def request(path, text, anchor, token):
            return {"path": str(path), "text": text, "workspace": {
                "roots": [str(self.root)], "method": "references",
                "includeDeclaration": True, "position": cursor(text, anchor, token),
            }}

        result = cache.query(request(self.entry, source, "(+ number 2)", "number"))
        self.assertNotIn("partial", result)
        self.assertEqual(len(result["workspace"]), 2)
        self.assertEqual(cache.index.done, {str(self.entry)})
        self.assertFalse(cache.index.inventory_complete)
        self.assertFalse(cache.index.contexts)
        self.assertFalse(cache.index.namespaces)
        private = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (begin
    (define (helper x) x)
    (define (greet x) (helper x))))
"""
        result = cache.query(request(self.lib, private, "(helper x))))", "helper"))
        self.assertNotIn("partial", result)
        self.assertEqual(len(result["workspace"]), 2)
        self.assertEqual(cache.index.done, {str(self.lib)})
        self.assertFalse(cache.index.inventory_complete)

    def test_local_reference_bypasses_inventory_file_limit(self):
        source = "(import (scheme base))\n(let ((number 1)) (+ number 2))\n"
        cache = WorkspaceCache()
        with patch("ocotillo.lsp.workspace.MAX_FILES", 0):
            result = cache.query({"path": str(self.entry), "text": source, "workspace": {
                "roots": [str(self.root)], "method": "references",
                "includeDeclaration": True, "position": cursor(source, "(+ number 2)", "number"),
            }})
        self.assertEqual(len(result["workspace"]), 2)
        self.assertNotIn("partial", result)
        self.assertFalse(cache.index.inventory_complete)

    def test_private_binding_referenced_by_exported_macro_is_not_assumed_local(self):
        source = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (begin
    (define (helper x) x)
    (define-syntax greet (syntax-rules () ((_ x) (helper x))))))
"""
        self.lib.write_text(source, encoding="utf-8")
        consumer = self.write("consumer.scm", "(import (scheme base) (demo words))\n(greet 1)")
        cache = WorkspaceCache()
        result = cache.query({"path": str(self.lib), "text": source,
                              "overlays": {str(self.entry): PROGRAM}, "workspace": {
            "roots": [str(self.root)], "method": "references",
            "includeDeclaration": True,
            "position": cursor(source, "(define (helper x)", "helper"),
        }})
        self.assertNotIn("workspace_error", result)
        self.assertIn(str(consumer), cache.index.done)
        self.assertGreaterEqual(len(result["workspace"]), 2)

    def test_reference_budget_returns_partial_and_continues_without_rename_graph(self):
        other = self.write("other.scm", "(import (scheme base) (demo words))\n(greet \"Other\")")
        cache = WorkspaceCache()
        request = {"path": str(self.entry), "text": PROGRAM, "workspace": {
            "roots": [str(self.root)], "method": "references", "includeDeclaration": True,
            "position": cursor(PROGRAM, '(greet "World")', "greet"),
        }}
        with patch("ocotillo.lsp.workspace.REFERENCE_SECONDS", 0):
            partial = cache.query(request)
        self.assertIn("partial", partial)
        self.assertTrue(partial["workspace"])
        self.assertEqual(cache.index.done, {str(self.entry)})
        self.assertNotIn(other.as_uri(), {item["uri"] for item in partial["workspace"]})
        previous = cache.index
        full = cache.query(request)
        self.assertIs(cache.index, previous)
        self.assertNotIn("partial", full)
        self.assertIn(other.as_uri(), {item["uri"] for item in full["workspace"]})
        self.assertFalse(cache.index.contexts)
        # A partial references index must never authorize a rename.
        request["workspace"]["method"] = "rename"
        request["workspace"]["newName"] = "welcome"
        renamed = cache.query(request)
        self.assertIn("workspace", renamed, renamed)
        self.assertIsNot(cache.index, previous)
        self.assertTrue(cache.index.contexts)

    def test_private_rename_bypasses_workspace_limit_and_validates_edits(self):
        source = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (begin
    (define (update-menu-speaker! label focused?)
      (if focused? label #f))
    (define (greet label)
      (when label (update-menu-speaker! label #t)))))
"""
        self.lib.write_text(source, encoding="utf-8")
        cache = WorkspaceCache()
        request = {"path": str(self.lib), "text": source, "workspace": {
            "roots": [str(self.root)], "method": "prepareRename",
            "position": cursor(source, "(define (update-menu-speaker!", "update-menu-speaker!"),
        }}
        with patch("ocotillo.lsp.workspace.MAX_FILES", 0):
            prepared = cache.query(request)
            self.assertEqual(prepared.get("workspace", {}).get("placeholder"),
                             "update-menu-speaker!", prepared)
            index = cache.index
            self.assertTrue(index.context_only)
            self.assertFalse(index.inventory_complete)
            self.assertEqual(index.done, {str(self.lib)})
            request["workspace"].update(method="rename", newName="refresh-speaker!")
            renamed = cache.query(request)
            self.assertIn("workspace", renamed, renamed)
            self.assertIs(cache.index, index)
            self.assertEqual(len(renamed["workspace"]), 2)
            self.assertTrue(all(edit["uri"] == self.lib.as_uri() and
                                edit["newText"] == "refresh-speaker!"
                                for edit in renamed["workspace"]))
            request["workspace"]["newName"] = "greet"
            self.assertIn("workspace_error", cache.query(request))
        self.assertEqual(self.lib.read_text(encoding="utf-8"), source)

    def test_private_rename_with_unobserved_quoted_name_is_refused(self):
        source = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (begin
    (define (helper x) x)
    (define (greet x) (list 'helper (helper x)))))
"""
        self.lib.write_text(source, encoding="utf-8")
        cache = WorkspaceCache()
        result = cache.query({"path": str(self.lib), "text": source, "workspace": {
            "roots": [str(self.root)], "method": "rename", "newName": "welcome",
            "position": cursor(source, "(define (helper x)", "helper"),
        }})
        self.assertIn("unindexed", result.get("workspace_error", ""), result)

    def test_exported_macro_prevents_private_rename_shortcut(self):
        source = """(define-library (demo words)
  (export greet)
  (import (scheme base))
  (begin
    (define (helper x) x)
    (define-syntax greet (syntax-rules () ((_ x) (helper x))))))
"""
        self.lib.write_text(source, encoding="utf-8")
        cache = WorkspaceCache()
        request = {"path": str(self.lib), "text": source, "workspace": {
            "roots": [str(self.root)], "method": "prepareRename",
            "position": cursor(source, "(define (helper x)", "helper"),
        }}
        with patch("ocotillo.lsp.workspace.MAX_FILES", 0):
            result = cache.query(request)
        self.assertIn("file limit", result.get("workspace_error", ""), result)

    @unittest.skipUnless(shutil.which("git"), "Git executable unavailable")
    def test_git_inventory_ignores_generated_sources_but_not_tracked_sources(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.write(".gitignore", "handoff/\nweb/vendor/\n")
        for i in range(520):
            self.write(f"handoff/copy-{i}.scm", "not part of this project")
        for i in range(16):
            self.write(f"web/vendor/copy-{i}.sld", "not part of this project")
        tracked = self.write("web/vendor/tracked.scm",
                             "(import (scheme base) (demo words))\n(greet \"Tracked\")")
        subprocess.run(["git", "-C", str(self.root), "add", "-f", str(tracked)], check=True)
        untracked = self.write("tests/new.scm",
                               "(import (scheme base) (demo words))\n(greet \"New\")")
        self.assertIn(tracked.as_uri(), {item["uri"] for item in self.refs()})
        result = self.query("rename", newName="welcome")
        documents = {doc["textDocument"]["uri"] for doc in result["documentChanges"]}
        self.assertIn(tracked.as_uri(), documents)
        self.assertIn(untracked.as_uri(), documents)
        self.assertEqual(len(documents), 5)
        # A newly unignored file must invalidate even an unchanged cached index.
        self.write(".gitignore", "handoff/\nweb/vendor/copy-*.sld\n")
        extra = self.write("web/vendor/extra.scm",
                           "(import (scheme base) (demo words))\n(greet \"Extra\")")
        self.assertIn(extra.as_uri(), {item["uri"] for item in self.refs()})

    @unittest.skipUnless(shutil.which("git"), "Git executable unavailable")
    def test_git_inventory_changes_invalidate_cached_references(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.write(".gitignore", "vendor/\n")
        other = self.write("vendor/consumer.scm",
                           "(import (scheme base) (demo words))\n(greet \"Other\")")
        cache = WorkspaceCache()
        request = {"path": str(self.entry), "text": PROGRAM, "workspace": {
            "roots": [str(self.root)], "method": "references",
            "position": cursor(PROGRAM, '(greet "World")', "greet"),
            "includeDeclaration": True,
        }}
        initial = cache.query(request)
        self.assertIn("workspace", initial, initial)
        self.assertNotIn(other.as_uri(), {item["uri"] for item in initial["workspace"]})
        previous = cache.index
        self.write(".gitignore", "")
        updated = cache.query(request)
        self.assertIn("workspace", updated, updated)
        self.assertIsNot(cache.index, previous)
        self.assertIn(other.as_uri(), {item["uri"] for item in updated["workspace"]})
        other.unlink()
        removed = cache.query(request)
        self.assertIn("workspace", removed, removed)
        self.assertNotIn(other.as_uri(), {item["uri"] for item in removed["workspace"]})

    def test_workspace_cache_reuses_and_invalidates_index(self):
        cache = WorkspaceCache()
        request = {"path": str(self.entry), "text": PROGRAM, "workspace": {
            "roots": [str(self.root)], "method": "prepareRename",
            "position": cursor(PROGRAM, '(greet "World")', "greet"),
        }}
        self.assertIn("workspace", cache.query(request))
        first = cache.index
        self.assertIn("workspace", cache.query(request))
        self.assertIs(cache.index, first)
        self.reexport.write_text(REEXPORT + "\n;; edit", encoding="utf-8")
        self.assertIn("workspace", cache.query(request))
        self.assertIsNot(cache.index, first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
