"""Documentation regression tests; no renderer or network required."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from docgen.inventory import definitions
from docgen.specs import REPORT_ARCHIVE, SOURCES, SRFIS, load_specs, standard, verify_sources
from docgen.build_docs import formals, guide_links, reference_label, reference_module, ROOT


class DocumentationTests(unittest.TestCase):
    def test_readme_adopted_library_status(self):
        from ocotillo import libraries

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        bundled = libraries.bundled_libraries()
        for edition in ("Red libraries", "Tangerine libraries"):
            row = next(line for line in readme.splitlines()
                       if line.startswith(f"| {edition} |"))
            _, _, available, _ = row.split("|")
            names = re.findall(r"`\(scheme ([^)]+)\)`", available)
            self.assertTrue(names, edition)
            for name in names:
                if name == "vector TAG":
                    from ocotillo import HOMOGENEOUS_VECTOR_TAGS
                    for tag in HOMOGENEOUS_VECTOR_TAGS:
                        with self.subTest(edition=edition, library=f"vector {tag}"):
                            self.assertIn(f"scheme_vector_{tag}", bundled)
                    continue  # Placeholder for the typed vector family.
                with self.subTest(edition=edition, library=name):
                    module = "scheme_" + name.replace("-", "_").replace(" ", "_")
                    self.assertIn(module, bundled)
        srfi_files = list((ROOT / "ocotillo" / "srfi").glob("srfi*.sld"))
        families = {re.match(r"srfi\d+", path.name)[0] for path in srfi_files}
        self.assertIn(f"{len(families)} bundled SRFI families", readme)
        status = (ROOT / "docs" / "compatibility.md").read_text(encoding="utf-8")
        self.assertEqual(status.count("<!-- R7RS-LARGE MATRIX -->"), 1)
        self.assertEqual(status.count("<!-- SRFI COUNTS -->"), 1)

    def test_upstream_snapshots(self):
        verify_sources()
        self.assertTrue(REPORT_ARCHIVE.is_file())
        self.assertFalse((SOURCES / 'r7rs').exists())
        specs = load_specs()
        self.assertIn("(map proc list1 list2 ...)", specs["r7rs"]["map"]["signatures"])
        self.assertEqual(set(specs), {"r7rs"})
        self.assertEqual(standard(["srfi", 158]), (158, "https://srfi.schemers.org/srfi-158/"))
        self.assertEqual(standard(["scheme", "generator"]), standard(["srfi", 158]))
        self.assertEqual(standard(["srfi", 999]), (999, "https://srfi.schemers.org/srfi-999/"))

    def test_reference_labels(self):
        self.assertEqual(reference_label(["srfi", 1]), "SRFI 1 - Lists")
        self.assertEqual(reference_label(["srfi", 160, "u8"]), "SRFI 160 - Homogeneous Numeric Vectors")
        self.assertEqual(reference_label(["srfi", 211, "low-level"]), "SRFI 211 - Macro Libraries")
        self.assertEqual(reference_label(["srfi", 290]), "SRFI 290 - Futures")
        self.assertEqual(reference_label(["scheme", "base"]), "(scheme base)")
        self.assertEqual(reference_label(["scheme", "vector", "u8"]), "(scheme vector u8)")
        self.assertEqual(reference_label(["ocotillo", "fetch"]), "(ocotillo fetch)")

    def test_source_helpers(self):
        self.assertEqual(formals("f", "args"), "(f . args)")
        self.assertEqual(formals("f", "(a b . rest)"), "(f a b . rest)")
        self.assertIn("https://github.com/", guide_links("[source](../README.md)"))
        self.assertEqual(guide_links("[local](repl.md)"), "[local](repl.md)")
        self.assertEqual(guide_links("[notes](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi158/)"),
                         "[notes](reference/srfi158.md)")
        metadata = definitions(ROOT / "ocotillo" / "srfi" / "srfi18.sld")
        self.assertIn("CPython", metadata[("srfi", 18)]["scribble"])
        self.assertIn("NotImplementedError", metadata["thread-terminate!"]["scribble"])
        boxes = definitions(ROOT / "ocotillo" / "srfi" / "srfi195.sld")
        self.assertEqual(boxes["box?"]["scheme_formals"], ["(obj)"])

    def test_original_chibi_scribble_suite(self):
        with tempfile.TemporaryDirectory() as cache:
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", "--library-path", str(SOURCES),
                 "--build-dir", cache, str(SOURCES / "run-scribble-tests.scm")],
                cwd=ROOT, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("TOTAL: 106 FAILURES: 0", run.stdout)

    def test_documentation_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "src"
            src.mkdir()
            (src / "fragment.sld").write_text("(import (scheme base))")
            (src / "example.sld").write_text(
                r'''(define-library (demo core)
  (import (deliberately unavailable))
  (include-library-declarations "exports.inc")
  (include-ci "procedures.scm")
  (begin (error "must never run")))
(define-library (demo)
  (import (prefix (only (demo core) square) core:))
  (export (rename core:square sq)))''')
            (src / "exports.inc").write_text("(export square)")
            (src / "procedures.scm").write_text(
                r'''  ;;> See \ref{square}, \ref["(demo)"]{sq} and \code{<x>}.
  (define (SQUARE X) (* X X))
  (define private 0)''')
            command = [sys.executable, "-m", "ocotillo", "docs", "--source", str(src)]
            for backend, extension in [("markdown", "md"), ("html", "html"), ("xml", "xml")]:
                with self.subTest(backend=backend):
                    dest = root / "reference"
                    run = subprocess.run(
                        [*command, "--format", backend, "--output", str(dest)],
                        cwd=ROOT, capture_output=True, text=True, timeout=60,
                    )
                    self.assertEqual(run.returncode, 0, run.stderr)
                    page = (dest / f"index.{extension}").read_text()
                    self.assertIn("(square x)", page)
                    self.assertIn("(sq x)", page)
                    self.assertNotIn("private", page)
                    self.assertIn("&lt;x&gt;", page)
                    self.assertEqual(page.count('href="#'), 6)
                    for target in re.findall(r'href="#([^"]+)"', page):
                        self.assertIn(f"{{#{target}}}" if backend == "markdown"
                                      else f'id="{target}"', page)
                    if backend == "xml":
                        from xml.etree import ElementTree

                        self.assertEqual(ElementTree.fromstring(page).tag, "article")

    def test_bad_reference_leaves_existing_page_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / "input.sld"
            page = Path(directory) / "index.md"
            page.write_text("existing page")
            for contents, expected in [
                ('(define-library (a) (include "input.sld"))', "circular"),
                (";;> See \\ref{absent}.\n(define-library (a))", "Unresolved"),
                ("(define-library (a)) (define-library (a))", "Duplicate"),
            ]:
                src.write_text(contents)
                run = subprocess.run(
                    [sys.executable, "-m", "ocotillo", "docs", "-s", str(src), "-o", str(page)],
                    cwd=ROOT, capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn(expected, run.stderr)
                self.assertEqual(page.read_text(), "existing page")

    def test_compiler_selected_exports_and_inert_expansion(self):
        """Trace active declarations, generated bindings and a renamed re-export."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "src"
            src.mkdir()
            (src / "trap.py").write_text(
                "from pathlib import Path\nPath(__file__).with_suffix('.ran').touch()\n"
                "def touch(): pass\n"
            )
            (src / "points.sld").write_text(r'''(define-library (points)
  (import (scheme base) (scheme case-lambda) (only trap touch))
  (cond-expand
    ((and ocotillo (library (scheme base)))
     (export make-point point? x set-x! width height scale)
     (include "points.scm"))
    (else (export inactive) (include "missing.scm")))
  (begin
    (define-syntax generate
      (syntax-rules ()
        ((_ name) (define (name factor . rest) factor))))
    ;;> See \ref{x}.
    (generate scale)
    (define-syntax opaque (begin (touch) (lambda (form) form)))
    (opaque never-execute)
    (touch)))''')
            (src / "points.scm").write_text(r'''(define-record-type point
  (make-point y x) point?
  ;;> Read the horizontal component.
  (x x set-x!)
  (y hidden-y))
;;> Dimensions in pixels.
(define-values
  (width height)
  (values 10 20))''')
            (src / "view.sld").write_text(r'''(define-library (view)
  (import (scheme base) (scheme case-lambda))
  (cond-expand
    (ocotillo (import (prefix (only (points) scale) p:))
              (export (rename p:scale zoom))))
  (export lookup unknown identity)
  (begin
    (define-syntax make-id (syntax-rules () ((_ x) (lambda (x) x))))
    ;;> Return the argument.
    (define identity (make-id arg))
    (cond-expand
      ((not ocotillo) (define (lookup wrong) #f))
      (else
        ;;> Find a point.
        (define lookup (case-lambda (() #f) ((name) name)))))))''')
            dest = root / "page.md"
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", "docs", "-s", str(src), "-o", str(dest)],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertFalse((src / "trap.ran").exists())
            self.assertFalse((src / ".scheme-build").exists())
            text = dest.read_text()
            for signature in ("(make-point y x)", "(point? obj)", "(x record)",
                              "(set-x! record value)", "(scale factor . rest)",
                              "(zoom factor . rest)", "(lookup)", "(lookup name)"):
                self.assertIn(signature, text)
            self.assertIn("(identity arg)", text)
            self.assertIn("Return the argument.", text)
            self.assertIn("<code>unknown</code>", text)
            self.assertIn("Find a point.", text)
            self.assertEqual(text.count("Dimensions in pixels."), 2)
            self.assertEqual(text.count("Read the horizontal component."), 2)
            self.assertEqual(text.count('href="#library-28706f696e747329-binding-78"'), 2)
            for private in ("inactive", "wrong", "hidden-y", "never-execute", "generate"):
                self.assertNotIn(private, text)

    def test_undecidable_conditional_keeps_direct_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "partial.sld"
            src.write_text(r'''(define-library (partial)
  (import (scheme base))
  (cond-expand ((library (unavailable external)) (export guessed)))
  (export known)
  (begin
    ;;> Still visible.
    (define (known x) x)))''')
            page = root / "index.html"
            run = subprocess.run(
                [sys.executable, "-m", "ocotillo", "docs", "-s", str(src), "-o", str(page)],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("Still visible.", page.read_text())
            self.assertIn("(known x)", page.read_text())
            self.assertNotIn("guessed", page.read_text())

    def test_generated_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "manual"
            run = subprocess.run(
                [sys.executable, "-m", "web.build_docs", str(output), "--markdown-only"],
                cwd=ROOT, capture_output=True, text=True, timeout=240,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertTrue((output / "coverage.md").exists())
            status = (output / "compatibility.md").read_text()
            readme = (ROOT / "README.md").read_text()
            matrix = readme.split("<!-- BEGIN R7RS-LARGE MATRIX -->", 1)[1].split(
                "<!-- END R7RS-LARGE MATRIX -->", 1)[0].strip()
            self.assertIn(matrix, status)
            self.assertIn("# Standards & Compatibility", status)
            self.assertIn("## Known limitations", status)
            self.assertFalse((output / "r7rs.md").exists())
            self.assertFalse((output / "fetch.md").exists())
            self.assertNotIn("<!-- R7RS-LARGE MATRIX -->", status)
            self.assertNotIn("<!-- SRFI COUNTS -->", status)
            fetch = (output / "fetch-futures.md").read_text()
            self.assertIn("# Fetch, Futures & Executors", fetch)
            self.assertIn("## Futures", fetch)
            self.assertIn("## Executors", fetch)
            self.assertIn("## Using them together", fetch)
            packaging = (output / "packaging.md").read_text()
            self.assertIn("ocotillo.library_sources", packaging)
            self.assertIn("](packaging.md)", (output / "index.md").read_text())
            self.assertIn("](packaging.md)", (output / "repl.md").read_text())
            generator = (output / "reference" / "scheme_generator.md").read_text()
            self.assertIn("make-range-generator", generator)
            self.assertIn("Binding origin: <code>srfi158</code>", generator)
            self.assertIn("https://srfi.schemers.org/srfi-158/", generator)
            self.assertIn("srfi158.md", generator)
            self.assertNotIn("Upstream specification excerpt", generator)
            self.assertNotIn("No description extracted yet.", generator)
            for module, srfi, binding in (
                ("scheme_hash_table", 125, "hash-table-ref"),
                ("scheme_set", 113, "bag-element-count"),
                ("scheme_stream", 41, "stream-cons"),
                ("scheme_ilist", 116, "ipair"),
                ("scheme_lseq", 127, "lseq-cdr"),
                ("scheme_rlist", 101, "rlist-ref"),
                ("scheme_ideque", 134, "ideque-add-front"),
                ("scheme_ephemeron", 124, "make-ephemeron"),
                ("scheme_fixnum", 143, "fx+/carry"),
                ("scheme_regex", 115, "regexp-search"),
                ("scheme_flonum", 144, "fl+*"),
                ("scheme_mapping", 146, "mapping-min-entry"),
                ("scheme_mapping_hash", 146, "hashmap-search"),
                ("scheme_show", 159, "show"),
            ):
                page = (output / "reference" / f"{module}.md").read_text()
                self.assertIn(binding, page)
                self.assertIn(f"https://srfi.schemers.org/srfi-{srfi}/", page)
                self.assertIn(f"srfi{srfi}.md", page)
            for number in (41, 101, 116, 127):
                page = (output / "reference" / f"srfi{number}.md").read_text()
                self.assertIn("## Implementation notes", page)
            rlist = (output / "reference" / "srfi101.md").read_text()
            self.assertIn("persistent regular-digit forest", rlist)
            self.assertIn("logarithmic binary concatenation", rlist)
            self.assertIn("shared and cyclic data", rlist)
            self.assertIn("argument count", rlist)
            self.assertNotIn("feature is not advertised", rlist)
            self.assertNotIn("skew-binary forest", rlist)
            self.assertNotIn("cyclic quoted random-access pairs are unsupported", rlist)
            logging = (output / "reference" / "srfi215.md").read_text()
            self.assertIn("https://srfi.schemers.org/srfi-215/", logging)
            self.assertIn("Its default callback retains", logging)
            self.assertNotIn("Upstream specification excerpt", logging)
            futures = (output / "reference" / "ocotillo_futures.md").read_text()
            self.assertIn("Wait for a future and return its values", futures)
            self.assertIn("<code>await</code>", futures)
            base = (output / "reference" / "scheme_base.md").read_text()
            self.assertIn("<code>when</code>", base)
            self.assertIn("**Syntax**", base)
            self.assertIn("Upstream specification excerpt", base)
            self.assertTrue((output / "credits.md").exists())
            inventory = json.loads((output / "inventory.json").read_text())
            srfi_libs = [lib for lib in inventory["libraries"] if lib["library"][0] == "srfi"]
            self.assertIn(f"**{len({lib['library'][1] for lib in srfi_libs})} bundled SRFI families**", status)
            self.assertIn(f"**{len(srfi_libs)} import names**", status)
            counts = {}
            reference_index = (output / "reference" / "index.md").read_text()
            from ocotillo import libraries

            private_modules = {"ocotillo_show_core", "ocotillo_show_columns",
                               "ssax_private_util", "sxml_private_strings"}
            public_modules = {lib["module"] for lib in inventory["libraries"]}
            self.assertTrue(private_modules <= set(libraries.bundled_libraries()))
            self.assertTrue(private_modules.isdisjoint(public_modules))
            self.assertIn("## XML and HTML", reference_index)
            self.assertTrue({"ssax_parsing", "htmlprag", "sxml_ddo_axes"} <= public_modules)
            self.assertFalse(any(module.startswith(("ssax_private_", "sxml_private_"))
                                 for module in public_modules))
            for module in private_modules:
                self.assertFalse((output / "reference" / f"{module}.md").exists())
                self.assertNotIn(f"{module}.md", reference_index)
            classes = (output / "reference" / "ocotillo_classes.md").read_text()
            self.assertIn("make-point", classes)
            for public in ("ocotillo_classes", "ocotillo_python", "ocotillo_keywords",
                           "ocotillo_fetch", "ocotillo_futures", "ocotillo_scheduler", "ocotillo_workers"):
                self.assertIn(public, public_modules)
                self.assertTrue((output / "reference" / f"{public}.md").exists())
                self.assertIn(f"{public}.md", reference_index)
            # Public facades retain the metadata of their private definitions.
            for module, name, origin in (
                ("srfi166_base", "show", "ocotillo_show_core"),
                ("srfi166_columnar", "columnar", "ocotillo_show_columns"),
            ):
                lib = next(lib for lib in inventory["libraries"] if lib["module"] == module)
                row = next(row for row in lib["exports"] if row["name"] == name)
                self.assertEqual(row["origin_module"], origin)
                self.assertIn("source", row)
                self.assertTrue(row.get("scheme_formals") or row.get("syntax_patterns"))
            srfi_numbers = sorted({lib["library"][1] for lib in inventory["libraries"]
                                   if lib["library"][0] == "srfi"})
            self.assertEqual(sorted(SRFIS), srfi_numbers)
            srfi_section = reference_index.split("## SRFIs\n", 1)[1].split("\n## ", 1)[0]
            rows = [re.sub(r"<[^>]+>", "", line)
                    for line in srfi_section.splitlines() if line.startswith("- ")]
            self.assertEqual(
                rows,
                [f"- [SRFI {n} - {SRFIS[n].name}](srfi{n}.md) {SRFIS[n].docket or ''}".rstrip()
                 for n in srfi_numbers],
            )
            for number, docket in ((121, "Red"), (158, "Tangerine"), (159, "Tangerine"),
                                   (210, "Yellow"), (152, None), (166, None), (290, None)):
                with self.subTest(srfi=number):
                    self.assertEqual(SRFIS[number].docket, docket)
            for lib in inventory["libraries"]:
                module = reference_module(lib)
                counts[module] = counts.get(module, 0) + len(lib["exports"])
                page = (output / "reference" / (module + ".md")).read_text()
                parts = lib["library"]
                if parts[0] == "srfi":
                    number = parts[1]
                    self.assertEqual(page.splitlines()[0], f"# {reference_label(parts)} {{#srfi-{number}}}")
                    name = "(" + " ".join(map(str, parts)) + ")"
                    self.assertIn(f"(import {name})", page)
                    self.assertIn(f"https://srfi.schemers.org/srfi-{number}/", page)
                    self.assertNotIn("Upstream specification excerpt", page)
                    self.assertNotIn("No description extracted yet.", page)
            for module, count in counts.items():
                page = (output / "reference" / (module + ".md")).read_text()
                self.assertEqual(page.count("\n### <code>"), count)
            srfi158 = (output / "reference" / "srfi158.md").read_text()
            self.assertIn("## Implementation notes", srfi158)
            self.assertIn("WebAssembly stack", srfi158)
            for number in (160, 211):
                page = (output / "reference" / f"srfi{number}.md").read_text()
                members = [lib for lib in inventory["libraries"]
                           if lib["library"][:2] == ["srfi", number]]
                for lib in members:
                    self.assertIn("{#" + lib["module"] + "}", page)
            self.assertFalse((output / "library-notes").exists())
            self.assertFalse((output / "library-guides").exists())
            srfi18 = next(lib for lib in inventory["libraries"] if lib["library"] == ["srfi", 18])
            self.assertIn("CPython", srfi18["scribble"])
            self.assertIn("NotImplementedError", next(row for row in srfi18["exports"]
                                                       if row["name"] == "thread-terminate!")["scribble"])
            self.assertFalse((ROOT / "docs" / "library-notes").exists())
            guide = (output / "libraries.md").read_text()
            self.assertIn("# Using libraries", guide)
            self.assertIn("## Import a library", guide)
            self.assertIn("## Find and install libraries", guide)
            self.assertIn("## Create your own library", guide)
            self.assertIn("reference/index.md", guide)
            self.assertNotIn("## Library implementation structure", guide)
            self.assertNotIn("## Yellow syntax and multiple values", guide)
            for module, snippet in (
                ("srfi101", "logical location"),
                ("srfi124", "Dead ephemerons"),
                ("srfi115", "Unicode 17 data"),
                ("srfi144", "85-digit reference"),
                ("srfi146", "bitmap-indexed persistent"),
                ("srfi159", "legacy symbol-based state interface"),
                ("srfi166", "Columns stream through"),
                ("srfi195", "Whole-box updates"),
                ("srfi210", "(apply/mv + (unbox b))"),
                ("scheme_load", "(load (string-append"),
                ("scheme_eval", "(environment import-set ...)"),
                ("scheme_r5rs", "transcript-off"),
            ):
                with self.subTest(reference=module):
                    page = (output / "reference" / f"{module}.md").read_text()
                    self.assertIn("## Guide", page)
                    self.assertIn(snippet, page)
                    self.assertNotIn(snippet, guide)


if __name__ == "__main__":
    unittest.main()
