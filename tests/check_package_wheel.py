"""Verify a real Scheme-library provider wheel in an isolated consumer environment."""

from __future__ import annotations

import os
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

# Only the test transport helpers come from the checkout. The child Python
# runs with -I and imports Ocotillo exclusively from the installed wheel.
sys.path.insert(0, str(Path(__file__).resolve().parent / "lsp"))
from lsp_client import Client, cursor, marked


def main():
    provider = distribution("ocotillo-test-scheme-provider")
    scheme = Path(provider.locate_file("ocotillo_test_provider/scheme")).resolve()
    library = scheme / "installed/greeting.sld"
    definition = scheme / "installed/body.scm"
    assert library.is_file() and definition.is_file(), "wheel omitted Scheme sources"
    source = (
        "(import (scheme base) (scheme write) (installed greeting))\n"
        '(display (greet "World"))\n'
    )
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        entry = root / "main.scm"
        entry.write_text(source, encoding="utf-8")
        env = {name: value for name, value in os.environ.items()
               if name not in ("AKKU_ENV", "R7RS_PATH", "PYTHONPATH", "XDG_CACHE_HOME")
               and not name.startswith("OCOTILLO_")}
        env.update(HOME=str(root / "home"), LOCALAPPDATA=str(root / "home"),
                   XDG_CACHE_HOME=str(root / "cache"))
        with patch.dict(os.environ, env, clear=True):
            run = subprocess.run(
                [sys.executable, "-I", "-B", "-m", "ocotillo", str(entry)],
                cwd=root, capture_output=True, text=True, timeout=30,
            )
            assert run.returncode == 0, run.stderr
            assert run.stdout == "Hello World", run.stdout
            client = Client(root)
            try:
                client.request("initialize", {"capabilities": {
                    "textDocument": {"publishDiagnostics": {"versionSupport": True}},
                }})
                client.notify("initialized", {})
                uri = entry.as_uri()
                client.notify("textDocument/didOpen", {"textDocument": {
                    "uri": uri, "languageId": "scheme", "version": 1, "text": source,
                }})
                note = client.notifications.get(timeout=15)
                assert note["params"]["diagnostics"] == [], note
                params = {"textDocument": {"uri": uri},
                          "position": cursor(source, '(greet "World")', "greet")}
                hover = client.request("textDocument/hover", params)
                assert "Greet the consumer." in hover["contents"]["value"], hover
                locations = client.request("textDocument/definition", params)
                assert any(item["uri"] == definition.as_uri() for item in locations), locations
                for version, (example, expected) in enumerate((
                    ("(import (scheme base) (installed gre¦))", "greeting"),
                    ("(import (scheme base) (only (installed greeting) gre¦))", "greet"),
                    ("(import (scheme base) (installed greeting))\n(gre¦ 1)", "greet"),
                ), 2):
                    text, position = marked(example)
                    client.notify("textDocument/didChange", {
                        "textDocument": {"uri": uri, "version": version},
                        "contentChanges": [{"text": text}],
                    })
                    reply = client.request("textDocument/completion", {
                        "textDocument": {"uri": uri}, "position": position,
                    })
                    assert expected in {item["label"] for item in reply["items"]}, reply
            finally:
                client.close()
    print("Installed provider wheel: runtime, LSP diagnostics, hover, definition and completion passed.")


if __name__ == "__main__":
    main()
