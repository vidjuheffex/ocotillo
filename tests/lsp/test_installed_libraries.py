"""Installed Scheme package discovery, without executing Python providers."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lsp_client import marked
from ocotillo import libraries
from ocotillo.lang.completion import complete
from ocotillo.lang.dependency_cache import DependencyCache
from ocotillo.lang.source_cache import SourceCache, file_stamp
from ocotillo.lsp.server import Snapshot
from ocotillo.lsp.worker import analyze
from ocotillo.package_sources import source_directories


PROGRAM = "(import (scheme base) (installed greeting))\n(greet 1)\n"
LIBRARY = """(define-library (installed greeting)
  (export greet)
  (import (scheme base))
  (begin
    ;;> Installed greeting.
    (define (greet x) (+ x 1))))
"""


class InstalledLibraryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.site = self.root / "site"
        self.site.mkdir()
        self.entry = self.root / "app/main.scm"
        self.entry.parent.mkdir()
        self.patch = patch.object(sys, "path", [str(self.site), *sys.path])
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    def provider(self, directory="provider", *, name="provider", entry="greeting"):
        metadata = self.write(
            f"site/{name}-1.0.dist-info/entry_points.txt",
            f"[ocotillo.library_sources]\n{entry} = {directory}.scheme\n",
        )
        library = self.write(f"site/{directory}/scheme/installed/greeting.sld", LIBRARY)
        self.write(f"site/{directory}/__init__.py", "raise RuntimeError('must not import')\n")
        return metadata, library

    def request(self, text=PROGRAM):
        return {"path": str(self.entry), "text": text}

    def test_discover_complete_and_navigate_without_loading_provider(self):
        _, library = self.provider()
        with patch("importlib.metadata.entry_points",
                   side_effect=AssertionError("must not consult executable providers")):
            configuration = libraries.source_settings(self.entry)
            found = libraries.find(("installed", "greeting"), configuration=configuration)
            self.assertEqual(found.path, library)
            self.assertTrue(found.name.startswith(libraries.SOURCE_LIBRARY_PREFIX))
            result = analyze(self.request())
            self.assertTrue(result["complete"], result["diagnostics"])
            bindings = [b for b in result["bindings"] if b["name"] == "greet"]
            self.assertTrue(any(b["definition"]["uri"] == library.as_uri()
                                and b["signature"] == "(greet x)" for b in bindings))
            for source, expected in (
                ("(import (scheme base) (installed gre¦))", "greeting"),
                ("(import (scheme base) (only (installed greeting) gre¦))", "greet"),
                ("(import (scheme base) (installed greeting))\n(gre¦ 1)", "greet"),
            ):
                text, position = marked(source)
                reply = complete({**self.request(text), "completion": position})
                self.assertIn(expected, {item["label"] for item in reply["completion"]["items"]})
        self.assertNotIn("provider", sys.modules)

    def test_precedence_and_legacy_provider_is_runtime_only(self):
        _, first = self.provider("alpha", name="alpha", entry="a")
        _, second = self.provider("beta", name="beta", entry="b")
        self.write("site/legacy-1.0.dist-info/entry_points.txt",
                   "[ocotillo.library_paths]\nlegacy = legacy:ROOT\n")
        self.write("site/legacy.py", "raise RuntimeError('must not import')\n")
        spec = ("installed", "greeting")
        config = libraries.source_settings(self.entry)
        self.assertEqual(libraries.find(spec, configuration=config).path, first)
        self.assertLess(config.package_path.index(first.parents[1]),
                        config.package_path.index(second.parents[1]))
        explicit = self.write("explicit/installed/greeting.sld", LIBRARY)
        config = libraries.source_settings(self.entry, library_path=[explicit.parents[1]])
        self.assertEqual(libraries.find(spec, configuration=config).path, explicit)
        project = self.write("app/installed/greeting.sld", LIBRARY)
        config = libraries.source_settings(self.entry)
        self.assertEqual(libraries.find(spec, configuration=config).path, project)
        project.unlink()
        env = self.write("env/installed/greeting.sld", LIBRARY)
        with patch.dict(os.environ, {"R7RS_PATH": str(env.parents[1])}):
            config = libraries.source_settings(self.entry)
            self.assertEqual(libraries.find(spec, configuration=config).path, env)
        self.assertNotIn("legacy", sys.modules)

    def test_malformed_missing_and_escaping_declarations(self):
        _, valid = self.provider()
        self.write("site/bad-1.0.dist-info/entry_points.txt",
                   "[ocotillo.library_sources]\n"
                   "object = provider:ROOT\n"
                   "parent = ../outside\n"
                   "absolute = /tmp\n"
                   "extra = provider.scheme [dev]\n"
                   "missing = no_such_package.scheme\n"
                   "empty =\n")
        self.write("site/malformed-1.0.dist-info/entry_points.txt",
                   "not an ini section\n")
        self.write("site/duplicates-1.0.dist-info/entry_points.txt",
                   "[ocotillo.library_sources]\na = provider.scheme\na = x\n")
        outside = self.root / "outside"
        outside.mkdir()
        try:
            (self.site / "escape").symlink_to(outside, target_is_directory=True)
        except OSError:
            pass
        else:
            self.write("site/escape-1.0.dist-info/entry_points.txt",
                       "[ocotillo.library_sources]\na = escape\n")
        self.assertEqual(source_directories(paths=[str(self.site)]), (valid.parents[1],))

    def test_install_metadata_directory_creation_and_uninstall_invalidate(self):
        missing = Snapshot(analyze(self.request()))
        self.assertFalse(missing.data["complete"])
        metadata, library = self.provider()
        self.assertFalse(missing.fresh(), "install must invalidate missing library results")
        initial = Snapshot(analyze(self.request()))
        self.assertTrue(initial.data["complete"], initial.data["diagnostics"])
        self.assertTrue(initial.fresh())
        metadata.unlink()
        self.assertFalse(initial.fresh(), "removing entry points must invalidate snapshot")
        absent = Snapshot(analyze(self.request()))
        self.assertFalse(absent.data["complete"])
        metadata.write_text("[ocotillo.library_sources]\ngreeting = future.scheme\n",
                            encoding="utf-8")
        self.assertFalse(absent.fresh(), "new metadata must invalidate snapshot")
        absent = Snapshot(analyze(self.request()))
        self.assertFalse(absent.data["complete"])
        self.write("site/future/scheme/installed/greeting.sld", LIBRARY)
        self.assertFalse(absent.fresh(), "previously missing root must invalidate snapshot")
        restored = Snapshot(analyze(self.request()))
        self.assertTrue(restored.data["complete"], restored.data["diagnostics"])
        self.assertTrue(library.exists())

    def test_metadata_change_and_source_edit_invalidate_dependency_template(self):
        metadata, library = self.provider()
        cache, reads = DependencyCache(), SourceCache()
        cold = analyze(self.request(), reads, cache)
        self.assertIsNotNone(cache.template)
        request = self.request(PROGRAM.replace("greet 1", "greet 2"))
        warm = analyze(request, reads, cache)
        self.assertEqual(cache.hits, 1)
        self.assertEqual(warm, analyze(request))
        previous = Snapshot(warm)
        library.write_text(LIBRARY.replace("Installed greeting.", "New greeting."), encoding="utf-8")
        self.assertFalse(previous.fresh())
        updated = analyze(request, reads, cache)
        self.assertEqual(cache.hits, 1)
        self.assertEqual(updated, analyze(request))
        self.assertTrue(any(b.get("documentation") == "New greeting." for b in updated["bindings"]))
        alternative = self.write("site/alternative/scheme/installed/greeting.sld", LIBRARY)
        metadata.write_text("[ocotillo.library_sources]\ngreeting = alternative.scheme\n",
                            encoding="utf-8")
        self.assertFalse(Snapshot(updated).fresh())
        redirected = analyze(request, reads, cache)
        self.assertEqual(cache.hits, 1)
        self.assertEqual(redirected, analyze(request))
        self.assertTrue(any(b.get("definition") and
                            b["definition"]["uri"] == alternative.as_uri()
                            for b in redirected["bindings"]))

    def test_absent_entry_point_file_is_watched(self):
        dist = self.site / "existing-1.0.dist-info"
        dist.mkdir()
        stamps = {}
        self.assertEqual(source_directories(paths=[str(self.site)],
                                            watch=lambda p: stamps.setdefault(p, file_stamp(p))), ())
        self.assertIn(dist / "entry_points.txt", stamps)
        self.assertIsNone(stamps[dist / "entry_points.txt"])
        self.assertIn(self.site, stamps)


if __name__ == "__main__":
    unittest.main(verbosity=2)
