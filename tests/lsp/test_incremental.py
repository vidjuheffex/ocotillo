"""Transport-level baseline for incremental analysis and transitive invalidation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from incremental_fixture import checked_query, transitive_fixture
from lsp_client import Client, cursor
from ocotillo.lsp.server import Server


class IncrementalAnalysisTests(unittest.TestCase):
    def test_shared_dependencies_across_edits(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = transitive_fixture(root, siblings=3, procedures=12, entry_forms=24)
            client = Client(root)
            try:
                client.request("initialize", {"rootUri": root.as_uri(), "capabilities": {
                    "textDocument": {"publishDiagnostics": {"versionSupport": True}},
                }})
                client.notify("initialized", {})
                uri = (root / "main.scm").as_uri()
                client.notify("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "languageId": "scheme", "version": 1, "text": source,
                }})
                note = client.notifications.get(timeout=10)
                self.assertEqual(note["params"]["uri"], uri)
                self.assertEqual(note["params"]["diagnostics"], [])
                for version in (1, 2, 3):
                    if version > 1:
                        source = source.replace(f"(define x {version - 1})",
                                                f"(define x {version})")
                        client.notify("textDocument/didChange", {
                            "textDocument": {"uri": uri, "version": version},
                            "contentChanges": [{"text": source}],
                        })
                    for method in ("hover", "definition", "local-definition",
                                   "completion", "signatureHelp"):
                        with self.subTest(version=version, method=method):
                            checked_query(client, root, source, method)
                # The entry imports only the layers, not the included file.
                # A transitive edit must still replace its metadata.
                body = root / "shared-body.scm"
                original = body.read_text(encoding="utf-8")
                saved = original.replace("Shared procedure documentation.", "Saved documentation.")
                body.write_text(saved, encoding="utf-8")
                checked_query(client, root, source, "hover", documentation="Saved documentation.")
                client.notify("textDocument/didOpen", {"textDocument": {
                    "uri": body.as_uri(), "languageId": "scheme", "version": 1,
                    "text": saved.replace("Saved documentation.", "Overlay documentation."),
                }})
                checked_query(client, root, source, "hover", documentation="Overlay documentation.")
                client.notify("textDocument/didClose", {"textDocument": {"uri": body.as_uri()}})
                checked_query(client, root, source, "hover", documentation="Saved documentation.")
            finally:
                client.close()

    def test_editor_queries_preserve_only_complete_unaffected_results(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source = transitive_fixture(root, siblings=3, procedures=12, entry_forms=24)
            path = str(root / "main.scm")
            other = str(root / "other.scm")
            body = root / "shared-body.scm"
            body_text = body.read_text(encoding="utf-8")
            server = Server()
            self.addCleanup(server.close)
            server.put(path, Path(path).as_uri(), source, 1)
            server.put(other, Path(other).as_uri(), "(import (scheme base))\\n1", 1)
            server.put(str(body), body.as_uri(), body_text, 1)
            anchor = "(public-proc 1 2)"
            completion = cursor(source, anchor, "public-proc")
            completion["character"] += len("public-pro")
            signature = cursor(source, anchor, "2")

            def query():
                return (server.completion(path, completion),
                        server.editor_query(path, signature, "signatureHelp"))

            original = query()
            self.assertTrue(all(result["complete"] for result in server.completions.values()))
            self.assertEqual(server.worker.requests, 2)
            server.put(other, Path(other).as_uri(), "(import (scheme base))\\n2", 2)
            unchanged = query()
            self.assertIs(original[0], unchanged[0])
            self.assertIs(original[1], unchanged[1])
            self.assertEqual(server.worker.requests, 2)

            # A transitive unsaved include edit invalidates both queries.
            changed = body_text.replace("Shared procedure documentation.", "Changed documentation.")
            server.put(str(body), body.as_uri(), changed, 2)
            updated = query()
            self.assertEqual(server.worker.requests, 4)
            self.assertIn("Changed documentation.", str(updated[0]))
            self.assertIn("Changed documentation.", str(updated[1]))
            self.assertNotEqual(original, updated)

            # Entry edits still rebuild; even a positive answer from a
            # partially read entry must not acquire a complete dependency set.
            broken = source + "(define unfinished"
            server.put(path, Path(path).as_uri(), broken, 2)
            query()
            self.assertEqual(server.worker.requests, 6)
            self.assertTrue(server.completions)
            self.assertTrue(all(not result["complete"] for result in server.completions.values()))
            server.put(other, Path(other).as_uri(), "(import (scheme base))\\n3", 3)
            self.assertFalse(server.completions)
            query()
            self.assertEqual(server.worker.requests, 8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
