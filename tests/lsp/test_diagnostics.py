"""Recovery and versioned push diagnostics through real stdio JSON-RPC."""

from __future__ import annotations

import io
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from lsp_client import Client, cursor
from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.read import IncompleteInput, SourceReader, SyntaxSourceReader
from ocotillo.lsp.worker import analyze
from ocotillo.lsp.server import DIAGNOSTIC_DELAY, Server, apply_changes
from ocotillo.lsp.protocol import read_message, write_message


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"

    def inspect(self, source):
        return ProjectAnalysis(self.path, text=source)

    def test_eof_list_recovery_preserves_local_scope(self):
        source = "(import (scheme base))\n(define (foo x) (let ((y x)) (+ y x"
        project = self.inspect(source)
        self.assertFalse(project.complete)
        x = project.at(2, len(source.splitlines()[1]))
        self.assertEqual(x["status"], "resolved")
        self.assertEqual(x["matches"][0]["binding"]["scope"], "local")
        errors = [d for d in project.diagnostics if d["code"] == "incomplete-input"]
        self.assertEqual(len(errors), 1)
        self.assertIn("3 closing parentheses", errors[0]["message"])
        self.assertEqual(errors[0]["range"]["start"], source.index("(+"))
        for reader in (SourceReader, SyntaxSourceReader):
            with self.assertRaises(IncompleteInput):
                list(reader(source))

    def test_stray_outer_delimiters_do_not_hide_later_forms(self):
        project = self.inspect("(import (scheme base))\n)\n.\n(define ok 42)\nok")
        self.assertFalse(project.complete)
        self.assertEqual(project.at(5, 1)["status"], "resolved")
        errors = [d for d in project.diagnostics if d["code"] == "read-error"]
        self.assertEqual([d["range"]["line"] for d in errors], [2, 3])
        self.assertTrue(all(d["severity"] == 1 for d in errors))

    def test_recover_inside_function_and_inspect_later_siblings(self):
        source = "(import (scheme base))\n(define (foo x) (if) (+ x 1))\n(foo 4)"
        project = self.inspect(source)
        self.assertFalse(project.complete)
        self.assertEqual(project.at(2, source.splitlines()[1].rindex("x") + 1)["status"], "resolved")
        self.assertEqual(project.at(3, 2)["status"], "resolved")
        self.assertTrue(any(d["code"] == "syntax-error" for d in project.diagnostics))

    def test_opaque_macro_is_information_not_a_proven_syntax_error(self):
        source = """(import (scheme base) (ocotillo python) ocotillo.lang.core)
(define-syntax opaque (er-macro-transformer (lambda (form rename compare) form)))
(define (foo x) (list (opaque unknown) x))
(foo 1)
"""
        project = self.inspect(source)
        self.assertFalse(project.complete)
        self.assertTrue(any(d["code"] == "analysis-gap" and d["severity"] == 3
                            for d in project.diagnostics), project.diagnostics)
        self.assertEqual(project.at(3, source.splitlines()[2].rindex("x") + 1)["status"], "resolved")
        self.assertFalse(project.unresolved_diagnostics())

    def test_unresolved_lint_uses_full_module_and_is_conservative(self):
        project = self.inspect("""(import (scheme base) (ocotillo python))
(define (foo x) (later x))
(define (later x) x)
(list foo missing-name math..unverified)
""")
        self.assertTrue(project.complete, project.diagnostics)
        lint = project.unresolved_diagnostics()
        self.assertEqual([d["message"] for d in lint], ["Unresolved Scheme binding: missing-name"])
        self.assertEqual(lint[0]["severity"], 2)
        project = self.inspect("(import (scheme base) (missing lib))\nunknown\n")
        self.assertTrue(any(d["code"] == "import-unavailable" and d["severity"] == 2
                            for d in project.diagnostics))
        self.assertFalse(project.unresolved_diagnostics())

    def test_unfinished_string_still_preserves_prefix_without_inventing_a_close(self):
        source = '(import (scheme base))\n(define foo 1)\n(list foo "unfinished'
        project = self.inspect(source)
        self.assertFalse(project.complete)
        self.assertEqual(project.at(2, 9)["status"], "resolved")
        self.assertEqual(project.at(3, 7)["status"], "not-analyzed")
        self.assertTrue(any(d["code"] == "incomplete-input" for d in project.diagnostics))

    def test_read_error_after_emoji_has_utf16_coordinates(self):
        source = '(import (scheme base))\n"😀" )'
        result = analyze({"path": str(self.path), "text": source})
        errors = [d for d in result["diagnostics"] if d["code"] == "read-error"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["location"]["range"], {
            "start": {"line": 1, "character": 5},
            "end": {"line": 1, "character": 6},
        })



class EditSchedulingTests(unittest.TestCase):
    def test_incremental_utf16_changes_apply_sequentially(self):
        source = '(import (scheme base))\r\n(list "😀" x)\r\n'
        def edit(line, start, end, text):
            return {"range": {"start": {"line": line, "character": start},
                              "end": {"line": line, "character": end}}, "text": text}
        # Emoji consumes two UTF-16 units; the second edit sees the new line.
        changes = [edit(1, 11, 12, "long-name"), edit(1, 11, 15, "short")]
        self.assertEqual(apply_changes(source, changes),
                         '(import (scheme base))\r\n(list "😀" short-name)\r\n')
        with self.assertRaisesRegex(ValueError, "surrogate"):
            apply_changes(source, [edit(1, 8, 9, "x")])
        with self.assertRaisesRegex(ValueError, "reversed"):
            apply_changes(source, [edit(1, 11, 10, "")])
        self.assertEqual(apply_changes(source, [{"text": "replacement"}]), "replacement")

    def test_edit_burst_schedules_latest_version_without_running_worker(self):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "main.scm"
            uri = path.as_uri()
            server = Server()
            self.addCleanup(server.close)
            server.publish_diagnostics = True
            server.diagnostic_versions = True
            server.outgoing = io.BytesIO()
            with patch("ocotillo.lsp.server.monotonic") as now:
                now.return_value = 10
                server.notification("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "version": 1, "text": "(import (scheme base))\n1",
                }})
                for version in range(2, 21):
                    now.return_value += DIAGNOSTIC_DELAY / 2
                    server.notification("textDocument/didChange", {
                        "textDocument": {"uri": uri, "version": version},
                        "contentChanges": [{"text": f"(import (scheme base))\n{version}"}],
                    })
                    server.flush_diagnostics()
                self.assertEqual(server.worker.requests, 0)
                self.assertEqual(len(server.pending_diagnostics), 1)
                now.return_value += DIAGNOSTIC_DELAY + 0.1
                server.flush_diagnostics()
                self.assertEqual(server.worker.requests, 1)
                self.assertEqual(server.published[uri]["version"], 20)
                self.assertFalse(server.pending_diagnostics)
                server.flush_diagnostics()
                self.assertEqual(server.worker.requests, 1)

    def test_input_drains_during_an_interactive_request(self):
        server = Server()
        entered = Event()
        received = Event()
        incoming = io.BytesIO()
        outgoing = io.BytesIO()
        for message in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            {"jsonrpc": "2.0", "id": 2, "method": "test/slow"},
            {"jsonrpc": "2.0", "method": "test/notification"},
            {"jsonrpc": "2.0", "id": 3, "method": "shutdown"},
            {"jsonrpc": "2.0", "method": "exit"},
        ):
            write_message(incoming, message)
        incoming.seek(0)

        def read(stream):
            message = read_message(stream)
            if message and message.get("method") == "test/notification":
                if not entered.wait(5):
                    raise ValueError("interactive request never started")
                received.set()
            return message

        original = server.request

        def request(method, params):
            if method == "test/slow":
                entered.set()
                return received.wait(5)
            return original(method, params)

        with patch("ocotillo.lsp.server.read_message", side_effect=read), \
                patch.object(server, "request", side_effect=request):
            self.assertEqual(server.serve(incoming, outgoing), 0)
        outgoing.seek(0)
        self.assertEqual(read_message(outgoing)["id"], 1)
        self.assertEqual(read_message(outgoing), {"jsonrpc": "2.0", "id": 2, "result": True})
        self.assertEqual(read_message(outgoing)["id"], 3)

    def test_cancelled_queued_request_never_reaches_analysis(self):
        server = Server()
        entered = Event()
        cancellation_read = Event()
        incoming = io.BytesIO()
        outgoing = io.BytesIO()
        for message in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            {"jsonrpc": "2.0", "id": 2, "method": "test/slow"},
            {"jsonrpc": "2.0", "id": 3, "method": "test/obsolete"},
            {"jsonrpc": "2.0", "method": "$/cancelRequest", "params": {"id": 3}},
            {"jsonrpc": "2.0", "id": 4, "method": "shutdown"},
            {"jsonrpc": "2.0", "method": "exit"},
        ):
            write_message(incoming, message)
        incoming.seek(0)

        def read(stream):
            message = read_message(stream)
            if message and message.get("method") == "$/cancelRequest":
                if not entered.wait(5):
                    raise ValueError("interactive request never started")
            if message and message.get("method") == "shutdown":
                cancellation_read.set()
            return message

        original = server.request

        def request(method, params):
            if method == "test/slow":
                entered.set()
                return cancellation_read.wait(5)
            self.assertNotEqual(method, "test/obsolete")
            return original(method, params)

        with patch("ocotillo.lsp.server.read_message", side_effect=read), \
                patch.object(server, "request", side_effect=request):
            self.assertEqual(server.serve(incoming, outgoing), 0)
        outgoing.seek(0)
        self.assertEqual(read_message(outgoing)["id"], 1)
        self.assertEqual(read_message(outgoing)["result"], True)
        self.assertEqual(read_message(outgoing), {"jsonrpc": "2.0", "id": 3,
                                                  "error": {"code": -32800,
                                                            "message": "request cancelled"}})
        self.assertEqual(read_message(outgoing)["id"], 4)

    def test_close_cancels_pending_diagnostics(self):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "main.scm"
            server = Server()
            self.addCleanup(server.close)
            server.publish_diagnostics = True
            server.outgoing = io.BytesIO()
            server.notification("textDocument/didOpen", {"textDocument": {
                "uri": path.as_uri(), "version": 1, "text": "1",
            }})
            self.assertTrue(server.pending_diagnostics)
            server.notification("textDocument/didClose", {
                "textDocument": {"uri": path.as_uri()},
            })
            self.assertFalse(server.pending_diagnostics)
            self.assertEqual(server.worker.requests, 0)


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "main.scm"
        self.uri = self.path.as_uri()
        self.client = Client(self.root)
        self.addCleanup(self.client.close)
        self.client.request("initialize", {"capabilities": {
            "textDocument": {"publishDiagnostics": {"versionSupport": True}},
        }})
        self.client.notify("initialized", {})

    def notify_open(self, uri, text, version=1):
        self.client.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "scheme", "version": version, "text": text,
        }})

    def change(self, uri, text, version):
        self.client.notify("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": version},
            "contentChanges": [{"text": text}],
        })

    def next_diagnostics(self):
        message = self.client.notifications.get(timeout=10)
        self.assertEqual(message["method"], "textDocument/publishDiagnostics")
        return message["params"]

    def test_publish_change_clear_close_and_late_version(self):
        invalid = "(import (scheme base))\n(+ 1"
        self.notify_open(self.uri, invalid)
        initial = self.next_diagnostics()
        self.assertEqual(initial["uri"], self.uri)
        self.assertEqual(initial["version"], 1)
        self.assertEqual(initial["diagnostics"][0]["code"], "incomplete-input")
        fixed = invalid + ")"
        self.change(self.uri, fixed, 2)
        self.assertEqual(self.next_diagnostics(), {
            "uri": self.uri, "version": 2, "diagnostics": [],
        })
        self.change(self.uri, invalid, 1)
        result = self.client.request("textDocument/hover", {
            "textDocument": {"uri": self.uri},
            "position": cursor(fixed, "(+ 1)", "+"),
        })
        self.assertNotIn("Partial analysis", result["contents"]["value"])
        self.assertTrue(self.client.notifications.empty())
        self.change(self.uri, fixed + "\nmisspelled", 3)
        warning = self.next_diagnostics()
        self.assertEqual(warning["version"], 3)
        self.assertEqual(warning["diagnostics"][0]["code"], "unresolved-binding")
        self.client.notify("textDocument/didClose", {"textDocument": {"uri": self.uri}})
        self.assertEqual(self.next_diagnostics(), {"uri": self.uri, "diagnostics": []})

    def test_incremental_edit_burst_publishes_latest_version(self):
        source = "(import (scheme base))\n(define x 1)\nx\n"
        self.notify_open(self.uri, source)
        self.assertEqual(self.next_diagnostics()["version"], 1)
        for version in range(2, 13):
            self.client.notify("textDocument/didChange", {
                "textDocument": {"uri": self.uri, "version": version},
                "contentChanges": [{"range": {
                    "start": {"line": 1, "character": 10},
                    "end": {"line": 1, "character": 11},
                }, "text": str(version % 10)}],
            })
        # An interactive query uses the current version immediately instead
        # of waiting for the scheduled diagnostic timer.
        result = self.client.request("textDocument/definition", {
            "textDocument": {"uri": self.uri},
            "position": {"line": 2, "character": 0},
        })
        self.assertEqual(result[0]["range"]["start"], {"line": 1, "character": 8})
        note = self.next_diagnostics()
        while note["version"] < 12:
            note = self.next_diagnostics()
        self.assertEqual(note, {"uri": self.uri, "version": 12, "diagnostics": []})
        self.assertTrue(self.client.notifications.empty())

    def test_implicit_builtin_hover_and_diagnostics(self):
        source = "(import (scheme base))\n(str 42)\n(len \"abc\")\nmisspelled\n"
        self.notify_open(self.uri, source)
        diagnostics = self.next_diagnostics()["diagnostics"]
        self.assertEqual([item["message"] for item in diagnostics],
                         ["Unresolved Scheme binding: misspelled"])
        hover = self.client.request("textDocument/hover", {
            "textDocument": {"uri": self.uri},
            "position": cursor(source, "(str 42)", "str"),
        })
        self.assertIn("builtins", hover["contents"]["value"])
        self.assertNotIn("unresolved", hover["contents"]["value"].lower())

    def test_dependency_change_clears_stale_diagnostics(self):
        lib = self.root / "helper.sld"
        original = "(define-library (helper) (export value) (import (scheme base)) (begin (define value 1)))"
        lib.write_text(original, encoding="utf-8")
        self.notify_open(lib.as_uri(), original)
        self.next_diagnostics()
        self.notify_open(self.uri, "(import (scheme base) (helper))\nmissing-name")
        initial = self.next_diagnostics()
        self.assertEqual(initial["diagnostics"][0]["code"], "unresolved-binding")
        self.change(lib.as_uri(), original.replace("value", "missing-name"), 2)
        cleared = self.next_diagnostics()
        self.assertEqual(cleared["uri"], self.uri)
        self.assertEqual(cleared["diagnostics"], [])
        self.assertEqual(self.next_diagnostics()["uri"], lib.as_uri())

    def test_unsupported_dependency_diagnostics_not_published_with_wrong_uri(self):
        lib = self.root / "broken.sld"
        lib.write_text("(define-library (broken) (export value) (import (scheme base)) (begin (define value 1)", encoding="utf-8")
        self.notify_open(self.uri, "(import (scheme base) (broken))\nvalue")
        items = self.next_diagnostics()["diagnostics"]
        self.assertTrue(items)
        self.assertTrue(all(item["range"]["start"]["line"] == 0 for item in items))
        self.assertTrue(all(item["severity"] != 1 for item in items))


if __name__ == "__main__":
    unittest.main(verbosity=2)
