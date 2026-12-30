"""Compile conditional source for the target, never for the compiler's host."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import __version__, compile_javascript
from ocotillo.lang.module import Compiler
from ocotillo.runtime.features import FEATURES as PYTHON_FEATURES


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class JavaScriptConditionalTests(unittest.TestCase):
    def run_module(self, source, *, libraries=None, library_path=(), filename=None,
                   script="console.log(String(value));"):
        with TemporaryDirectory() as directory:
            path = Path(directory, "test.mjs")
            path.write_text(compile_javascript(source, libraries=libraries,
                           library_path=library_path, filename=filename))
            return subprocess.check_output(
                ["node", "--input-type=module", "-e",
                 f"import value from {json.dumps(str(path))};\n" + script],
                text=True, timeout=10).strip()

    def test_identifier_syntax_is_a_sublibrary_only(self):
        self.assertEqual(self.run_module("""
            (import (scheme base))
            (cond-expand
              ((and (library (srfi 211 identifier-syntax))
                    (not (library (srfi 211)))
                    (not (library (srfi 211 variable-transformer)))
                    (not srfi-211)) 42)
              (else 0))"""), "42")

    def test_same_source_selects_execution_target(self):
        source = """(import (scheme base))
          (cond-expand
            ((and javascript (not python)
                  (library (ocotillo javascript)) (not (library (ocotillo python)))
                  (library (ocotillo fetch)) (library (srfi 291))
                  (library (ocotillo futures)) (library (srfi 290))) 42)
            ((and python (not javascript)
                  (library (ocotillo python)) (not (library (ocotillo javascript)))
                  (library (ocotillo fetch)) (library (srfi 291))) 24)
            (else 0))"""
        # Compile JavaScript before and between ordinary Python expansions:
        # no process-wide capability state is overwritten.
        self.assertEqual(self.run_module(source), "42")
        for _ in range(2):
            compiler = Compiler()
            compiler.bootstrap()
            self.assertEqual(compiler.evaluate_source(source, "<cond-expand>"), 24)
            self.assertEqual(self.run_module(source), "42")

    def test_feature_list_matches_cond_expand_and_excludes_host_features(self):
        source = """(import (scheme base))
          (features)"""
        actual = self.run_module(source, script="""
            const names = [];
            for (let p = value; p !== null; p = p.cdr) names.push(Symbol.keyFor(p.car));
            console.log(JSON.stringify(names));
        """)
        names = json.loads(actual)
        self.assertIn("javascript", names)
        self.assertIn("ocotillo", names)
        self.assertIn(f"ocotillo-{__version__}", names)
        self.assertEqual(len(set(names)), len(names))
        features = sorted(set(PYTHON_FEATURES) | set(names) | {"not-a-feature", "browser", "node"})
        source = "(import (scheme base)) (vector " + " ".join(
            f"(cond-expand ({name} #t) (else #f))" for name in features) + ")"
        result = self.run_module(source, script="console.log(JSON.stringify(value));")
        self.assertEqual(json.loads(result), [name in names for name in features])
        self.assertNotIn("python", names)
        self.assertIn("srfi-180", names)
        self.assertNotIn("r7rs", names)  # the standalone target remains a subset
        for name in ("linux", "windows", "darwin", "posix", "unix", "x86-64",
                     "aarch64", "little-endian", "big-endian", "browser", "node"):
            self.assertNotIn(name, names)

    def test_library_availability_matches_target_imports(self):
        source = """(import (scheme base))
          (cond-expand
            ((and (library (scheme base)) (library (scheme case-lambda))
                  (library (scheme lazy)) (library (scheme char))
                  (library (scheme complex)) (library (srfi 180))
                  (library (scheme cxr)) (library (scheme time))
                  (not (library (scheme write))) (not (library (srfi 64)))
                  (not (library (ocotillo scheduler))) (not (library (ocotillo workers)))
                  (not (library (ocotillo python))) (not (library math))
                  (not (library (math))) (not (library (nonexistent example)))
                  (not (library (ocotillo javascript |node:path|))))
              42)
            (else 0))"""
        self.assertEqual(self.run_module(source), "42")

    def test_program_conditional_import_and_unselected_branch_not_expanded(self):
        self.assertEqual(self.run_module("""
            (import (scheme base))
            (cond-expand
              ((and javascript (library (ocotillo javascript)))
                (import (ocotillo javascript)))
              (python (import (ocotillo python)))
              (else (import (nonexistent library))))
            (define sqrt (attribute-ref (js-global "Math") "sqrt"))
            (sqrt 1764)
        """), "42")

    def test_define_library_declarations_and_macro_use_site(self):
        libraries = {
            ("app", "select"): """
                (define-library (app select)
                  (export answer choose)
                  (cond-expand
                    ((and javascript (library (ocotillo javascript)))
                      (import (scheme base) (ocotillo javascript))
                      (begin (define answer ((js-global "parseInt") "40"))))
                    (else (import (does not exist))))
                  (begin
                    (define-syntax choose
                      (syntax-rules ()
                        ((_ yes no) (cond-expand
                          ((and javascript (library (ocotillo fetch))) yes)
                          (else no)))))))
            """,
        }
        self.assertEqual(self.run_module("""
            (import (scheme base) (app select))
            (choose (+ answer 2) (unknown-procedure))
        """, libraries=libraries), "42")

    def test_renamed_syntax_and_local_conditional(self):
        self.assertEqual(self.run_module("""
            (import (rename (scheme base) (cond-expand choose) (else fallback)))
            (let ((x 40))
              (choose ((not (or python (library (ocotillo python)))) (+ x 2))
                      (fallback 0)))
        """), "42")

    def test_user_source_discovery_and_no_initialization_for_probe(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app").mkdir()
            (root / "app" / "disk.sld").write_text("""
                (define-library (app disk)
                  (export value)
                  (import (scheme base))
                  (cond-expand (javascript (begin (define value 40)))
                    (else (import (invalid library)))))
            """)
            # This library would fail if a probe attempted to link or execute it.
            (root / "app" / "unlinked.sld").write_text("not a library")
            libraries = {("app", "inline"): """
                (define-library (app inline)
                  (export value)
                  (import (scheme base))
                  (begin (define value 2)))
            """}
            self.assertEqual(self.run_module("""
                (import (scheme base))
                (cond-expand
                  ((and (library (app disk)) (library (app inline))
                        (library (app unlinked)) (not (library (app missing))))
                    (import (rename (app disk) (value a)) (rename (app inline) (value b))))
                  (else (import (does not exist))))
                (+ a b)
            """, libraries=libraries, library_path=(root,)), "42")
            self.assertEqual(self.run_module("""
                (import (scheme base))
                (cond-expand ((library (app disk)) 42) (else 0))
            """, filename=root / "main.scm"), "42")

    def test_unused_feature_tests_emit_no_runtime(self):
        expected = compile_javascript("(import (scheme base)) (+ 40 2)")
        actual = compile_javascript("""
            (import (scheme base))
            (cond-expand ((and javascript (library (ocotillo fetch))) (+ 40 2))
                        (else (unsupported)))
        """)
        self.assertEqual(actual, expected)
