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
            (define counter (make-object (attribute-ref host "Counter") 40))
            (+ 0 (call-method counter "add" 2))
        """), "42")

    def test_property_write_and_object_identity(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define obj (attribute-ref host "object"))
            (attribute-set! obj "value" (scheme->js 42))
            (if (js-eq? obj (attribute-ref host "object"))
                (js->scheme (attribute-ref obj "value")) 0)
        """), "42")

    def test_native_global_and_number_conversion(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (+ 2 (call-method (js-global "Math") "sqrt" 1600))
        """), "42")

    def test_foreign_scalar_and_array_conversions(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define result (js-array->vector (vector->js-array
                (vector #f "🌵" (js-null) (js-undefined)))))
            (if (vector-ref result 0) 0
                (if (js-null? (vector-ref result 2))
                    (if (js-undefined? (vector-ref result 3))
                        (string-length (vector-ref result 1)) 0)
                    0))
        """), "1")

    def test_direct_and_cps_callbacks(self):
        for body in ("(+ x 1)", "(call/cc (lambda (k) (k (+ x 1))))"):
            with self.subTest(body=body):
                self.assertEqual(self.run_module(IMPORTS + f"""
                    (define (increment x) {body})
                    (define callback (js-callback increment))
                    (if (call-method host "same" callback increment)
                        (call-method host "invoke" increment 41)
                        0)
                """), "42")

    def test_shared_dot_syntax_and_cps(self):
        for force in ("", "(call/cc (lambda (k) (k #t)))"):
            with self.subTest(force=force):
                self.assertEqual(self.run_module(IMPORTS + f"""
                    (define counter (make-object host.Counter 40))
                    (define-syntax read-value
                      (syntax-rules () ((_ obj) obj.value)))
                    (define-syntax write-value
                      (syntax-rules () ((_ obj x) (set! obj.value x))))
                    {force}
                    (write-value counter 38)
                    (.add counter 2)
                    (counter.add 2)
                    (read-value counter)
                """), "42")

    def test_dot_resolves_method_before_evaluating_arguments(self):
        for expression in ("(.method host.ordering host.ordering.argument)",
                           "(host.ordering.method host.ordering.argument)"):
            for force in ("", "(call/cc (lambda (k) (k #t)))"):
                with self.subTest(expression=expression, force=force):
                    self.assertEqual(self.run_module(IMPORTS + force + "\n" + expression), "42")

    def test_dot_module_reference_is_a_native_import(self):
        source = """(import (scheme base) (ocotillo javascript))
            (node:path..basename "/tmp/example.scm")"""
        self.assertEqual(self.run_module(source), "example.scm")
        with self.assertRaisesRegex(NotImplementedError, "require compile_javascript"):
            compile_expression(source)

    def test_shared_dot_syntax_keeps_scheme_lazy_internal(self):
        source = """(import (scheme base) (scheme lazy) (ocotillo javascript))
            (define promised (delay (+ 40 2)))
            (force promised)"""
        js = compile_javascript(source)
        self.assertNotIn("import *", js)
        self.assertNotIn("$ffi", js)
        self.assertEqual(self.run_module(source), "42")
        self.assertEqual(self.run_module(IMPORTS + """
            (import (scheme lazy))
            (define promised (delay (call-method (make-object host.Counter 40) "add" 2)))
            (force promised)
        """), "42")

    def test_dot_syntax_is_opt_in_and_hygienic(self):
        self.assertEqual(self.run_module("""
            (import (scheme base) (except (ocotillo javascript) dot-syntax))
            (define a.b 42)
            a.b
        """), "42")
        libraries = {("app", "dot"): """
            (define-library (app dot)
              (export read-value)
              (import (scheme base) (only (ocotillo javascript) dot-syntax))
              (begin (define-syntax read-value
                       (syntax-rules () ((_ obj) obj.value)))))
        """}
        self.assertEqual(self.run_module("""
            (import (scheme base) (app dot) (only (ocotillo javascript) attribute-ref)
                    (rename (ocotillo javascript |./ffi-host.mjs|) (namespace host)))
            (define object (attribute-ref host "object"))
            (read-value object)
        """, libraries=libraries), "40")

    def test_shared_attribute_and_item_helpers(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define counter (make-object host.Counter 38))
            (define add (method-ref counter "add"))
            (add 2)
            (item-set! counter "value" (+ (item-ref counter "value") 2))
            (item-set! counter "temp" #t)
            (item-delete! counter "temp")
            (if (attribute-exists? counter "temp") 0
                (attribute-ref/default counter "value" 0))
        """), "42")

    def test_native_functions_are_first_class_procedures(self):
        for force in ("", "(call/cc (lambda (k) (k #t)))"):
            with self.subTest(force=force):
                self.assertEqual(self.run_module(IMPORTS + force + """
                    (define sqrt (attribute-ref (js-global "Math") "sqrt"))
                    (define fn (attribute-ref host "same"))
                    (if (and (procedure? sqrt) (js-value? sqrt)
                             (not (procedure? host.object))
                             (js-eq? sqrt (attribute-ref (js-global "Math") "sqrt"))
                             (fn sqrt sqrt))
                        (+ (apply sqrt '(1600)) (car (map sqrt '(4))))
                        0)
                """), "42")

    def test_explicit_bigint_and_automatic_scalars(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (if (call-method host "same" 42 (scheme->js-number 42))
                (if (call-method host "same" 42 (scheme->js 42))
                    0
                    (if (exact? host.object.value)
                        (+ host.object.value 2) 0))
                0)
        """), "42")

    def test_callback_boundary(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define saved #f)
            (define callback (js-callback (lambda (x)
                (scheme->js (+ 1 (call/cc (lambda (k) (set! saved k) (js->scheme x))))))))
            (call-method host "invoke" callback (scheme->js 41))
            (guard (e (else (error-object-message e)))
                (call-method host "invoke"
                    (js-callback (lambda (x) (saved (js->scheme x)))) (scheme->js 4)))
        """), "JavaScript method call: continuation crossed JavaScript invocation")

    def test_host_errors_and_conversion_rejection(self):
        for expression, message in (
            ('((attribute-ref host "fail"))', "JavaScript call: host failure"),
            ('(js->scheme (js-null))', "js->scheme requires"),
            ('(attribute-set! host.object "value" 9007199254740993)', "safe exact integer"),
            ('(attribute-set! host.object "value" (vector 1 2))', "convert explicitly"),
            ('(attribute-set! host.object "value" 1/3)', "convert explicitly"),
            ('(scheme->js-number 9007199254740993)', "safe exact integer"),
            ('(= (scheme->js 1) (scheme->js 1))', "opaque JavaScript value"),
            ('(+ (scheme->js 1) 2)', "opaque JavaScript value"),
            ('(apply + (list 2 (scheme->js 1)))', "opaque JavaScript value"),
            ('(abs (scheme->js 1))', "opaque JavaScript value"),
            ('(quotient (scheme->js 1) 2)', "opaque JavaScript value"),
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
                    (ffi:js->scheme (ffi:attribute-ref (ffi:attribute-ref host "object") "value")))))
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
                    (syntax-rules () ((_)(js->scheme (attribute-ref (attribute-ref host "object") "value")))))))
        """}
        self.assertEqual(self.run_module("""
            (import (scheme base) (app ffi))
            (if (js-global "Math") (+ (get-value) 2) 0)
        """, libraries=libraries), "42")

    def test_removed_interop_aliases_are_not_exported(self):
        for name in ("js-ref", "js-set!", "js-invoke", "js-new", "js-call"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(JavaScriptCompileError, name):
                    compile_javascript(f"(import (only (ocotillo javascript) {name})) 42")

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
