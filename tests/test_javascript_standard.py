"""Standalone standard-library inventory, selection and SRFI 180 behavior."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import Session, compile_javascript

ROOT = Path(__file__).parent
IMPORTS = "(import (scheme base) (srfi 180))\n"


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class JavaScriptStandardTests(unittest.TestCase):
    def run_module(self, source, script="console.log(String(value))"):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "entry.mjs"
            path.write_text(compile_javascript(source), encoding="utf-8")
            result = subprocess.run(
                ["node", "--input-type=module", "-e", "import value from './entry.mjs';" + script],
                cwd=directory, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def test_all_procedures_link(self):
        appendix = (ROOT / "r7rs/appendix-a.txt").read_text()
        for lib in ("char", "cxr", "complex", "inexact", "time"):
            with self.subTest(lib=lib):
                names = appendix.split(f"[{lib}]")[1].split("[")[0].split()
                source = f"(import (scheme base) (scheme {lib})) (vector {' '.join(names)})"
                self.assertEqual(self.run_module(source, """
                    console.log(value.length, value.every(x => typeof x === "function"));
                """), f"{len(names)} true")

    def test_browser_fixture_on_both_targets(self):
        source = (ROOT / "javascript/standard.scm").read_text(encoding="utf-8")
        expected = '{"n":9007199254740993,"n":"Straße"}'
        self.assertEqual(str(Session().eval(source)), expected)
        self.assertEqual(self.run_module(source), expected)

    def test_srfi_180_suite(self):
        # Run the same Scheme assertions as the Python SRFI 64 suite, replacing
        # only its test harness. The browser target has no SRFI 64 dependency.
        suite = (ROOT / "test_srfi180.scm").read_text(encoding="utf-8")
        header, _, tests = suite.partition("\n")
        self.assertEqual(header, "(import (scheme base) (srfi 180) (srfi 64))")
        harness = """
          (define-syntax test-group (syntax-rules () ((_ name test ...) (begin test ...))))
          (define (test-assert name ok) (unless ok (error name)))
          (define (test-equal name a b) (test-assert name (equal? a b)))
          (define (test-eq name a b) (test-assert name (eq? a b)))
        """
        self.assertEqual(self.run_module(IMPORTS + harness + tests + "\n42"), "42")

    def test_json_callback_control(self):
        self.assertEqual(self.run_module(IMPORTS + """
          (call/cc (lambda (exit)
            (json-fold (lambda (x acc) (exit x)) (lambda (x) x) list list list
                       0 (open-input-string "[42,0]"))))
        """), "42")
        self.assertEqual(self.run_module(IMPORTS + """
          (define out (open-output-string))
          (define saved #f)
          (define again #t)
          (json-write #(1 2)
            (lambda (piece)
              (write-string piece out)
              (unless saved (call/cc (lambda (k) (set! saved k))))))
          (if again (begin (set! again #f) (saved 0)) (get-output-string out))
        """), "[1,2]1,2]")

    def test_selective_inclusion(self):
        pure = compile_javascript("(+ 40 2)")
        self.assertEqual(pure, compile_javascript("""
            (import (scheme base) (scheme char) (scheme time) (scheme cxr)
                    (scheme complex) (scheme inexact) (srfi 180)) (+ 40 2)"""))
        folded = compile_javascript("(import (scheme char)) (char-foldcase #\\A)")
        for absent in ("$uppercode", "$lowercode", "$json", "$numbers", "$control"):
            self.assertNotIn(absent, folded)
        write = compile_javascript(IMPORTS + "(json-write 42 (open-output-string))")
        for absent in ("$fetch", "$jsonevents", "$jsonparse", "globalThis.fetch", "await "):
            self.assertNotIn(absent, write)
        self.assertNotIn("$control", compile_javascript(IMPORTS + "(json-null? 'null)"))
