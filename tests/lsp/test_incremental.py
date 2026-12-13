"""Transport-level baseline for incremental analysis and transitive invalidation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from incremental_fixture import checked_query, transitive_fixture
from lsp_client import Client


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
