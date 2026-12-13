"""A generated diamond-shaped Scheme dependency graph for LSP regression tests.

The shared library has an included body, a private helper and a hygienic
macro. Sibling libraries expand that macro many times and one reexports
both a renamed procedure and the macro. Nothing here is private source.
"""

from lsp_client import cursor


def transitive_fixture(root, *, siblings=8, procedures=120, entry_forms=240):
    root.joinpath("shared.sld").write_text(
        '(define-library (shared) (export shared-proc scoped)\n'
        '  (import (scheme base) (only fixturehelper fixture-identity))\n'
        '  (include "shared-body.scm"))\n', encoding="utf-8",
    )
    root.joinpath("fixturehelper.py").write_text(
        'from pathlib import Path\nPath(__file__).with_suffix(".ran").touch()\n'
        'def fixture_identity(value):\n    return value\n', encoding="utf-8",
    )
    body = (
        ";;> Shared procedure documentation.\n"
        "(define (shared-proc left right) (+ (fixture-identity left) right))\n"
        "(define (hidden n) (+ n 1))\n"
        "(define-syntax scoped\n"
        "  (syntax-rules () ((_ name value body) (let ((name (hidden value))) body))))\n"
    )
    body += "\n".join(
        f"(define (private-{i} x) (scoped n x (+ n {i})))"
        for i in range(procedures)
    ) + "\n"
    root.joinpath("shared-body.scm").write_text(body, encoding="utf-8")
    imports = []
    for i in range(siblings):
        name = f"layer-{i}"
        imports.append(f"({name})")
        exports = " ".join(f"f{i}-{j}" for j in range(procedures))
        if i == 0:
            exports += " public-proc scoped"
        definitions = "\n".join(
            f"(define (f{i}-{j} x) (scoped n x (shared-proc n {j})))"
            for j in range(procedures)
        )
        root.joinpath(f"{name}.sld").write_text(
            f"(define-library ({name}) (export {exports})\n"
            "  (import (scheme base) "
            + ("(shared) (rename (only (shared) shared-proc) (shared-proc public-proc))"
               if i == 0 else "(shared)")
            + ")\n  (begin\n" + definitions + "))\n", encoding="utf-8",
        )
    entry = "\n".join(
        f"(define (use-{j} x) (f{j % siblings}-{j % procedures} x))"
        for j in range(entry_forms)
    )
    return (
        "(import (scheme base) " + " ".join(imports) + ")\n"
        + entry + "\n(define x 1)\n"
        "(define (hidden n) n)\n"
        "(public-proc 1 2)\n"
        "(scoped local x (+ local 3))\n"
    )


def checked_query(client, root, text, method, *, documentation="Shared procedure documentation."):
    """Assert editor answers, not just that a request returned without error."""
    anchor = "(public-proc 1 2)"
    position = cursor(text, anchor, "public-proc")
    if method == "signatureHelp":
        position = cursor(text, anchor, "2")
    elif method == "completion":
        position["character"] += len("public-pro")
    elif method == "local-definition":
        position = cursor(text, "(+ local 3)", "local")
    result = client.request(
        "textDocument/" + ("definition" if method == "local-definition" else method),
        {"textDocument": {"uri": (root / "main.scm").as_uri()}, "position": position},
    )
    if method == "hover":
        value = result["contents"]["value"]
        assert documentation in value and "Partial analysis" not in value, result
    elif method == "definition":
        definition, = result
        assert definition["uri"] == (root / "shared-body.scm").as_uri(), result
        assert definition["range"]["start"]["line"] == 1, result
    elif method == "local-definition":
        definition, = result
        assert definition["uri"] == (root / "main.scm").as_uri(), result
        assert definition["range"]["start"] == cursor(
            text, "(scoped local x", "local"), result
    elif method == "completion":
        assert "public-proc" in {item["label"] for item in result["items"]}, result
    elif method == "signatureHelp":
        assert result["activeParameter"] == 1, result
        assert [p["label"] for p in result["signatures"][0]["parameters"]] == [
            "left", "right"], result
    else:
        raise ValueError(method)
    assert not root.joinpath("fixturehelper.ran").exists()
    return result
