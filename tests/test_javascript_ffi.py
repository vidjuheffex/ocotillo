"""Execute the target-specific JavaScript boundary in Node."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import JavaScriptCompileError, compile_javascript
from ocotillo.lang.javascript import compile_expression

FIXTURES = Path(__file__).parent / "javascript"
IMPORTS = """(import (scheme base) (ocotillo javascript)
    (rename (ocotillo javascript |./ffi-host.mjs|) (namespace host)))\n"""


class JavaScriptFFITests(unittest.TestCase):
    def run_module(self, source, script="console.log(String(value));", *, libraries=None):
        if not shutil.which("node"):
            self.skipTest("requires Node.js")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy(FIXTURES / "ffi-host.mjs", root)
            (root / "entry.mjs").write_text(compile_javascript(source, libraries=libraries))
            result = subprocess.run(
                ["node", "--input-type=module", "-e",
                 "import value from './entry.mjs';\n" + script],
                cwd=root, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def test_static_import_and_bound_method(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define counter (js-new (js-ref host "Counter") (scheme->js 40)))
            (js->scheme (js-invoke counter "add" (scheme->js 2)))
        """), "42")

    def test_property_write_and_object_identity(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define obj (js-ref host "object"))
            (js-set! obj "value" (scheme->js 42))
            (if (js-eq? obj (js-ref host "object"))
                (js->scheme (js-ref obj "value")) 0)
        """), "42")

    def test_native_global_and_number_conversion(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (+ 2 (js->scheme
                      (js-invoke (js-global "Math") "sqrt" (scheme->js-number 1600))))
        """), "42")

    def test_foreign_scalar_and_array_conversions(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define result (js-array->vector (vector->js-array
                (vector (scheme->js #f) (scheme->js "🌵") (js-null) (js-undefined)))))
            (if (js-value? (vector-ref result 0))
                (if (js->scheme (vector-ref result 0)) 0
                    (if (js-null? (vector-ref result 2))
                        (if (js-undefined? (vector-ref result 3))
                            (string-length (js->scheme (vector-ref result 1))) 0)
                        0))
                0)
        """), "1")

    def test_direct_and_cps_callbacks(self):
        for body in ("(+ (js->scheme x) 1)",
                     "(call/cc (lambda (k) (k (+ (js->scheme x) 1))))"):
            with self.subTest(body=body):
                self.assertEqual(self.run_module(IMPORTS + f"""
                    (define (increment x) (scheme->js {body}))
                    (define callback (js-callback increment))
                    (if (js-eq? callback (js-callback increment))
                        (js->scheme (js-call (js-ref host "invoke") callback (scheme->js 41)))
                        0)
                """), "42")

    def test_callback_boundary(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define saved #f)
            (define callback (js-callback (lambda (x)
                (scheme->js (+ 1 (call/cc (lambda (k) (set! saved k) (js->scheme x))))))))
            (js-invoke host "invoke" callback (scheme->js 41))
            (guard (e (else (error-object-message e)))
                (js-invoke host "invoke"
                    (js-callback (lambda (x) (saved (js->scheme x)))) (scheme->js 4)))
        """), "JavaScript method call: continuation crossed JavaScript invocation")

    def test_host_errors_and_conversion_rejection(self):
        for expression, message in (
            ('(js-call (js-ref host "fail"))', "JavaScript call: host failure"),
            ('(js->scheme (js-null))', "js->scheme requires"),
            ('(js-set! (js-ref host "object") "value" 42)', "expected a JavaScript value"),
            ('(scheme->js-number 9007199254740993)', "safe exact integer"),
            ('(= (scheme->js 1) (scheme->js 1))', "opaque JavaScript value"),
            ('(+ (scheme->js 1) 2)', "opaque JavaScript value"),
        ):
            with self.subTest(expression=expression):
                actual = self.run_module(IMPORTS + f"""
                    (guard (e (else (error-object-message e))) {expression})
                """)
                self.assertIn(message, actual)

    def test_module_import_from_linked_library(self):
        libraries = {("app", "interop"): """
            (define-library (app interop)
                (export answer)
                (import (scheme base) (prefix (ocotillo javascript) ffi:)
                        (rename (ocotillo javascript |./ffi-host.mjs|) (namespace host)))
                (begin (define (answer)
                    (ffi:js->scheme (ffi:js-ref (ffi:js-ref host "object") "value")))))
        """}
        self.assertEqual(self.run_module("""
            (import (scheme base) (app interop))
            (+ (answer) 2)
        """, libraries=libraries), "42")

    def test_macro_private_namespace_and_reexport(self):
        libraries = {("app", "ffi"): """
            (define-library (app ffi)
                (export get-value js-global)
                (import (scheme base) (ocotillo javascript)
                        (rename (ocotillo javascript |./ffi-host.mjs|) (namespace host)))
                (begin (define-syntax get-value
                    (syntax-rules () ((_)(js->scheme (js-ref (js-ref host "object") "value")))))))
        """}
        self.assertEqual(self.run_module("""
            (import (scheme base) (app ffi))
            (if (js-global "Math") (+ (get-value) 2) 0)
        """, libraries=libraries), "42")

    def test_selective_runtime_and_expression_restriction(self):
        js = compile_javascript("(import (scheme base) (ocotillo javascript)) (+ 40 2)")
        self.assertNotIn("$ffi", js)
        js = compile_javascript('(import (ocotillo javascript)) (js-global "Math")')
        self.assertNotIn("$control", js)
        with self.assertRaisesRegex(NotImplementedError, "require compile_javascript"):
            compile_expression(IMPORTS + "(scheme->js 42)")
        with self.assertRaises(JavaScriptCompileError):
            compile_javascript("(import (only (ocotillo javascript) nonexistent)) 42")


if __name__ == "__main__":
    unittest.main()
