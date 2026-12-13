"""Transport-level baseline for incremental analysis and transitive invalidation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from incremental_fixture import checked_query, transitive_fixture
from lsp_client import Client, cursor
from ocotillo.lsp.server import Server
from ocotillo import names
from ocotillo.lang.analysis import ProjectAnalysis
from ocotillo.lang.dependency_cache import DependencyCache, GraphCopy
from ocotillo.lang.source_cache import SourceCache
from ocotillo.lsp.worker import analyze, index_snapshot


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
            server.put(other, Path(other).as_uri(), "(import (scheme base))\n1", 1)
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
            server.put(other, Path(other).as_uri(), "(import (scheme base))\n2", 2)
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
            server.put(other, Path(other).as_uri(), "(import (scheme base))\n3", 3)
            self.assertFalse(server.completions)
            query()
            self.assertEqual(server.worker.requests, 8)



class DependencyTemplateTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = self.root / "main.scm"
        self.source = transitive_fixture(self.root, siblings=3, procedures=12, entry_forms=24)
        self.cache = DependencyCache()
        self.reads = SourceCache()

    def project(self, source=None, **options):
        return ProjectAnalysis(
            self.path, text=self.source if source is None else source,
            source_cache=self.reads, dependency_cache=self.cache, **options,
        )

    def equivalent(self, source=None, **options):
        text = self.source if source is None else source
        warm = self.project(text, **options)
        fresh = ProjectAnalysis(self.path, text=text, **options)
        self.assertEqual(warm.complete, fresh.complete, warm.diagnostics)
        self.assertEqual(index_snapshot(warm), index_snapshot(fresh))
        return warm

    def test_fresh_binding_graph_and_source_provenance(self):
        first = self.equivalent()
        self.assertIsNotNone(self.cache.template)
        self.assertEqual(self.cache.hits, 0)
        for i in (2, 3, 4):
            edited = self.source.replace("(define x 1)", f"(define x {i})")
            warm = self.equivalent(edited)
            self.assertTrue(warm.complete, warm.diagnostics)
            self.assertFalse(set(first.envs.values()) & set(warm.envs.values()))
            shared = first.providers[("shared",)]
            clone = warm.providers[("shared",)]
            self.assertIsNot(shared, clone)
            self.assertIsNot(shared._macro_.scoped, clone._macro_.scoped)
            self.assertIsNot(shared._macro_.scoped.env, clone._macro_.scoped.env)
        self.assertEqual(self.cache.hits, 3)
        # Incomplete entry text should not force dependency expansion again.
        self.equivalent(self.source + "(define unfinished")
        self.assertEqual(self.cache.hits, 4)

    def test_completion_and_signature_share_dependency_template(self):
        self.project()
        anchor = "(public-proc 1 2)"
        completion = cursor(self.source, anchor, "public-proc")
        completion["character"] += len("public-pro")
        for method, position in (("completion", completion),
                                 ("signatureHelp", cursor(self.source, anchor, "2"))):
            request = {"path": str(self.path), "text": self.source, method: position}
            self.assertEqual(analyze(request, self.reads, self.cache), analyze(request))
        self.assertEqual(self.cache.hits, 2)

    def test_include_disk_overlay_and_python_resolution_changes(self):
        self.project()
        body = self.root / "shared-body.scm"
        original = body.read_text(encoding="utf-8")
        changed = original.replace("Shared procedure documentation.", "Changed documentation.")
        # Opening a dependency without editing it must not disable reuse.
        self.equivalent(overlays={str(body): original})
        self.assertEqual(self.cache.hits, 1)
        self.equivalent(overlays={str(body): changed})
        self.assertEqual(self.cache.hits, 1)
        self.equivalent(overlays={str(body): changed})
        self.assertEqual(self.cache.hits, 2)
        # Closing an edited overlay returns to disk, not the cached overlay.
        self.equivalent()
        self.assertEqual(self.cache.hits, 2)
        self.equivalent()
        self.assertEqual(self.cache.hits, 3)
        body.write_text(changed, encoding="utf-8")
        self.equivalent()
        self.assertEqual(self.cache.hits, 3)
        self.equivalent()
        self.assertEqual(self.cache.hits, 4)

        # A new package takes precedence over the previous module file,
        # even though the old file and its timestamps are unchanged.
        package = self.root / "fixturehelper"
        package.mkdir()
        (package / "__init__.py").write_text(
            "def fixture_identity(value, other=None):\n    return value\n", encoding="utf-8",
        )
        self.equivalent()
        self.assertEqual(self.cache.hits, 4)
        self.equivalent()
        self.assertEqual(self.cache.hits, 5)
        self.assertFalse(self.root.joinpath("fixturehelper.ran").exists())

    def test_configuration_and_scheme_resolution_changes(self):
        # The original dependency is in a lower-precedence search root.
        high = self.root / "high"
        high.mkdir()
        self.equivalent(library_path=(high,))
        self.equivalent(library_path=(high,))
        self.assertEqual(self.cache.hits, 1)
        original = (self.root / "shared.sld").read_text(encoding="utf-8")
        (high / "shared.sld").write_text(original, encoding="utf-8")
        (high / "shared-body.scm").write_text(
            (self.root / "shared-body.scm").read_text(encoding="utf-8")
            .replace("Shared procedure documentation.", "Shadowed documentation."),
            encoding="utf-8",
        )
        self.equivalent(library_path=(high,))
        self.assertEqual(self.cache.hits, 1)
        self.equivalent(library_path=(high,))
        self.assertEqual(self.cache.hits, 2)
        self.equivalent()
        self.assertEqual(self.cache.hits, 2)


    def test_pair_graph_copy_excludes_ephemeron_bookkeeping(self):
        from weakref import ref

        from ocotillo.runtime.ephemerons import (
            make_ephemeron, ephemeron_key, ephemeron_datum,
        )
        from ocotillo.runtime.pairs import Pair

        pair = Pair(42, ())
        pair.cdr = pair
        # Keep an association and a weak reference alive on the original.
        datum = Pair(pair, ())
        ephemeron = make_ephemeron(pair, datum)
        original_ref = ref(pair)
        copier = GraphCopy(object(), object(), (), {}, {})
        clone = copier.finish(pair)
        self.assertIsNot(clone, pair)
        self.assertEqual(clone.car, 42)
        self.assertIs(clone.cdr, clone)
        self.assertIsNone(clone.__weakref__)
        self.assertFalse(hasattr(clone, "_Z_ephemeron_entries"))
        self.assertIs(original_ref(), pair)
        self.assertIs(ephemeron_key(ephemeron), pair)
        self.assertIs(ephemeron_datum(ephemeron), datum)
        self.assertIs(datum.car, pair)

    def test_generated_macro_environment_and_entry_mutation(self):
        (self.root / "generated.sld").write_text(
            """(define-library (generated)
  (export invoke-generated set-hidden!)
  (import (scheme base))
  (begin
    (define hidden 0)
    (define-syntax set-hidden!
      (syntax-rules () ((_ value) (set! hidden value))))
    (define-syntax make-helper
      (syntax-rules ()
        ((_ name)
         (begin
           (define (private-step x) (+ x 1))
           (define-syntax name
             (syntax-rules () ((_ value) (private-step value))))))))
    (make-helper invoke-generated)))
""", encoding="utf-8",
        )
        first_source = (
            "(import (scheme base) (generated))\n"
            "(define (private-step x) x)\n(set-hidden! 42)\n(invoke-generated 1)\n"
        )
        first = self.equivalent(first_source)
        self.assertTrue(first.complete, first.diagnostics)
        self.assertIsNotNone(self.cache.template)
        env = first.providers[("generated",)]._macro_.__dict__[names.munge("invoke-generated")].env
        self.assertTrue(env.introduced)
        edited = first_source.replace("(set-hidden! 42)\n", "")
        warm = self.equivalent(edited)
        self.assertTrue(warm.complete, warm.diagnostics)
        self.assertEqual(self.cache.hits, 1)
        new_env = warm.providers[("generated",)]._macro_.__dict__[names.munge("invoke-generated")].env
        self.assertIsNot(env, new_env)
        self.assertEqual(set(env.introduced), set(new_env.introduced))
        self.assertFalse(set(env.aliases) & set(new_env.aliases))

    def test_cond_expand_rebinds_the_project_callback(self):
        self.project()
        source = self.source + "\n(cond-expand ((library (late)) (+ 1 2)) (else 0))\n"
        (self.root / "late.sld").write_text(
            "(define-library (late) (export) (import (scheme base)))", encoding="utf-8",
        )
        warm = self.equivalent(source)
        self.assertTrue(warm.complete, warm.diagnostics)
        self.assertEqual(self.cache.hits, 1)
        self.assertEqual(warm.library_resolutions[("late",)], self.root / "late.sld")

    def test_more_than_128_sources_with_and_without_dependency_cache(self):
        imports = []
        for i in range(160):
            name = f"wide-{i}"
            imports.append(f"({name})")
            (self.root / f"{name}.sld").write_text(
                f"(define-library ({name}) (export value-{i}) "
                f"(import (scheme base)) (begin (define value-{i} {i})))",
                encoding="utf-8",
            )
        source = "(import (scheme base) " + " ".join(imports) + ")\nvalue-159\n"
        first = self.equivalent(source)
        self.assertTrue(first.complete, first.diagnostics)
        self.assertGreaterEqual(len(first.sources), 161)
        self.assertIsNotNone(self.cache.template)
        warm = self.equivalent(source)
        self.assertTrue(warm.complete, warm.diagnostics)
        self.assertEqual(self.cache.hits, 1)
        self.assertEqual(warm.remaining_source_chars, first.remaining_source_chars)
        binding = warm.at(2, 1)
        self.assertEqual(binding["status"], "resolved", binding)
        self.assertEqual(binding["matches"][0]["binding"]["origin"], "(wide-159)")

    def test_source_character_budget_on_disk_overlay_and_cache_restore(self):
        first = self.equivalent()
        self.assertTrue(first.complete, first.diagnostics)
        size = sum(len(source.text) for source in first.sources.values())
        warm = self.equivalent(source_char_limit=size)
        self.assertTrue(warm.complete, warm.diagnostics)
        self.assertEqual(warm.remaining_source_chars, 0)
        self.assertEqual(self.cache.hits, 1)

        short = self.equivalent(source_char_limit=size - 1)
        self.assertFalse(short.complete)
        self.assertEqual(self.cache.hits, 1)
        self.assertEqual(self.cache.last_event, "miss: source character budget")
        self.assertTrue(any(
            item["code"] == "analysis-limit" and "source character limit" in item["message"]
            for item in short.diagnostics
        ), short.diagnostics)

        body = self.root / "shared-body.scm"
        larger = body.read_text(encoding="utf-8") + "\n"
        overlay = self.equivalent(source_char_limit=size, overlays={str(body): larger})
        self.assertFalse(overlay.complete)
        self.assertEqual(self.cache.hits, 1)
        self.assertTrue(any(
            item["code"] == "analysis-limit" and "source character limit" in item["message"]
            for item in overlay.diagnostics
        ), overlay.diagnostics)

    def test_cache_limit_falls_back_without_partial_analysis(self):
        with patch("ocotillo.lang.dependency_cache._MAX_OBJECTS", 1):
            first = self.equivalent()
            second = self.equivalent()
            self.assertTrue(first.complete, first.diagnostics)
            self.assertTrue(second.complete, second.diagnostics)
            self.assertIsNone(self.cache.template)
            self.assertEqual(self.cache.hits, 0)


class ResolutionFreshnessTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = str(self.root / "main.scm")
        self.source = transitive_fixture(self.root, siblings=2, procedures=4, entry_forms=8)

    def server(self, source=None, **options):
        server = Server(**options)
        self.addCleanup(server.close)
        server.put(self.path, Path(self.path).as_uri(),
                   self.source if source is None else source, 1)
        return server

    def test_new_higher_priority_scheme_library_invalidates_snapshot_and_query(self):
        high = self.root / "high"
        high.mkdir()
        server = self.server(library_path=(high,))
        first = server.snapshot(self.path)
        position = cursor(self.source, "(public-proc 1 2)", "2")
        old = server.editor_query(self.path, position, "signatureHelp")
        (high / "shared.sld").write_text(
            (self.root / "shared.sld").read_text(encoding="utf-8"), encoding="utf-8",
        )
        (high / "shared-body.scm").write_text(
            (self.root / "shared-body.scm").read_text(encoding="utf-8")
            .replace("Shared procedure documentation.", "Shadowed documentation."),
            encoding="utf-8",
        )
        self.assertFalse(first.fresh())
        new = server.editor_query(self.path, position, "signatureHelp")
        self.assertIn("Shadowed documentation.", str(new))
        self.assertNotEqual(old, new)
        snapshot = server.snapshot(self.path)
        self.assertTrue(snapshot.data["complete"], snapshot.data["diagnostics"])

    def test_configuration_change_invalidates_snapshot_without_entry_edit(self):
        body = (self.root / "shared-body.scm").read_text(encoding="utf-8")
        declaration = (self.root / "shared.sld").read_text(encoding="utf-8")
        (self.root / "shared.sld").unlink()
        (self.root / "shared-body.scm").unlink()
        for name in ("first", "second"):
            folder = self.root / name
            folder.mkdir()
            (folder / "shared.sld").write_text(declaration, encoding="utf-8")
            (folder / "shared-body.scm").write_text(
                body.replace("Shared procedure documentation.", name + " documentation."),
                encoding="utf-8",
            )
        config = self.root / "pyproject.toml"
        config.write_text('[tool.ocotillo]\nlibrary-path = ["first"]\n', encoding="utf-8")
        server = self.server()
        position = cursor(self.source, "(public-proc 1 2)", "2")
        old = server.editor_query(self.path, position, "signatureHelp")
        self.assertIn("first documentation.", str(old))
        config.write_text('[tool.ocotillo]\nlibrary-path = ["second"]\n', encoding="utf-8")
        updated = server.editor_query(self.path, position, "signatureHelp")
        self.assertIn("second documentation.", str(updated))

    def test_python_package_shadowing_invalidates_signature_help(self):
        source = "(import (scheme base) (only fixturehelper fixture-identity))\n(fixture-identity 1)\n"
        server = self.server(source)
        position = cursor(source, "(fixture-identity 1)", "1")
        first = server.editor_query(self.path, position, "signatureHelp")
        self.assertEqual(first["signatures"][0]["label"], "fixture_identity(value)")
        package = self.root / "fixturehelper"
        package.mkdir()
        (package / "__init__.py").write_text(
            "def fixture_identity(value, other=None):\n    return value\n", encoding="utf-8",
        )
        updated = server.editor_query(self.path, position, "signatureHelp")
        self.assertEqual(updated["signatures"][0]["label"], "fixture_identity(value, other=None)")
        self.assertFalse((self.root / "fixturehelper.ran").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
