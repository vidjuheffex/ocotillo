"""Native Promise and Scheme future interoperability in Node."""

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import JavaScriptCompileError, compile_javascript

FIXTURES = Path(__file__).parent / "javascript"
IMPORTS = """(import (scheme base) (srfi 290) (ocotillo javascript)
    (rename (ocotillo javascript |./future-host.mjs|) (namespace host)))\n"""


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class JavaScriptFutureTests(unittest.TestCase):
    def run_module(self, source, script="console.log(String(value));", *, exports=(), libraries=None):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy(FIXTURES / "future-host.mjs", root)
            (root / "entry.mjs").write_text(
                compile_javascript(source, exports=exports, libraries=libraries))
            result = subprocess.run(
                ["node", "--input-type=module", "-e",
                 "import value from './entry.mjs';\n" + script],
                cwd=root, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def test_lazy_eager_nested_and_multiple_values(self):
        self.assertEqual(self.run_module("""
            (import (scheme base) (srfi 290))
            (define count 0)
            (define lazy (make-lazy-future
                (lambda () (set! count (+ count 1)) (values 20 22))))
            (define eager (async (touch lazy)))
            (if (and (future? lazy) (not (future-ready? lazy)))
                (call-with-values (lambda () (await eager))
                  (lambda (a b)
                    (call-with-values (lambda () (touch lazy))
                      (lambda (c d)
                        (if (and (= count 1) (future-ready? lazy) (= a c) (= b d))
                            (+ a b) 0)))))
                0)
        """), "42")

    def test_port_parameter_survives_suspension(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define outer (current-output-port))
            (define buf (open-output-string))
            (define job
              (parameterize ((current-output-port buf))
                (async (await (promise->future (.delayed host 0)))
                       (write-string "job")
                       (eq? buf (current-output-port)))))
            (and (await job) (eq? outer (current-output-port)) (get-output-string buf))
        """), "job")

    def test_native_futures_and_async_callbacks(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define result
              (promise->future
                (.invokeAsync host
                  (lambda (x) (+ x (await (promise->future (.delayed host 2)))))
                  40)))
            (await result)
        """), "42")

    def test_native_callable_in_suspensible_program(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define delayed host.delayed)
            (define (compute x)
              (+ x (await (promise->future (delayed 2)))))
            (await (async (compute 40)))
        """), "42")

    def test_thenable_and_outbound_promise(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define f (async (+ 40 (await (promise->future (.thenable host 2))))))
            (await (promise->future (future->promise f)))
        """), "42")

    def test_json_callbacks_suspend_in_the_same_driver(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (import (srfi 180))
            (define p (open-input-string "[42]"))
            (define (pause) (await (promise->future (.delayed host 0 1))))
            (define data (json-read (lambda () (pause) (read-char p))))
            (define out (open-output-string))
            (json-write data (lambda (s) (pause) (write-string s out)))
            (get-output-string out)
        """), "[42]")

    def test_rejection_and_scheme_raise(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define failure (async (raise 40)))
            (+ (guard (e (else e)) (await failure))
               (guard (e (else (if (string=? e.message "broken") 2 0)))
                 (await (promise->future (.rejectLater host "broken")))))
        """), "42")

    def test_parameter_and_handler_are_restored_after_suspension(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define p (make-parameter 0))
            (define f (parameterize ((p 40))
              (make-lazy-future (lambda ()
                (guard (e (else (+ (p) e)))
                  (await (promise->future (.delayed host 0)))
                  (raise 2))))))
            (parameterize ((p 100))
              (define result (await f))
              (if (= (p) 100) result 0))
        """), "42")

    def test_interleaved_parameter_bindings_and_dynamic_wind(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define p (make-parameter 0))
            (define enters 0)
            (define leaves 0)
            (define (worker n delay)
                (parameterize ((p n))
                  (dynamic-wind
                    (lambda () (set! enters (+ enters 1)))
                    (lambda ()
                      (await (promise->future (.delayed host 0 delay)))
                      (p))
                    (lambda () (set! leaves (+ leaves 1))))))
            (define a (async (worker 19 12)))
            (define b (async (worker 23 1)))
            (define results (await-all (list a b)))
            (if (and (= enters 2) (= leaves 2) (= (p) 0))
                (+ (car results) (car (cdr results))) 0)
        """), "42")

    def test_same_future_continuation_after_await(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (await (async
              (let ((saved #f) (counter 0))
                (let ((x (call/cc (lambda (k) (set! saved k) 0))))
                  (await (promise->future (.delayed host 0 1)))
                  (set! counter (+ counter 1))
                  (if (= counter 1) (saved 42) x)))))
        """), "42")

    def test_continuation_cannot_escape_to_other_future(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define saved #f)
            (await (async (call/cc (lambda (k) (set! saved k) 0))))
            (define second (async (saved 42)))
            (guard (e (else (if (string=? (error-object-message e)
                "continuation crossed JavaScript future invocation") 42 0)))
              (await second))
        """), "42")

    def test_await_all_starts_every_lazy_future(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define started 0)
            (define a (make-lazy-future (lambda ()
                (await (promise->future (.delayed host 0 5)))
                (if (= started 1) 40 0))))
            (define b (make-lazy-future (lambda () (set! started 1) 2)))
            (define results (await-all (list a b)))
            (+ (car results) (car (cdr results)))
        """), "42")

    def test_outbound_rejection_and_alias_identity(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (if (and (js-eq? spawn make-eager-future) (js-eq? touch await))
                (guard (e (else e))
                  (await (promise->future (future->promise (async (raise 42))))))
                0)
        """), "42")

    def test_suspending_wind_hooks(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define count 0)
            (dynamic-wind
              (lambda ()
                (await (promise->future (.delayed host 0 1)))
                (set! count (+ count 20)))
              (lambda () (await (async 0)))
              (lambda ()
                (await (promise->future (.delayed host 0 1)))
                (set! count (+ count 22))))
            count
        """), "42")

    def test_timeout_and_observer_withdrawal(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define count 0)
            (define f (make-lazy-future (lambda ()
              (await (promise->future (.delayed host 40 10))))))
            (define withdraw (future-on-ready! f (lambda (x) (set! count 100))))
            (withdraw) (withdraw)
            (future-on-ready! f (lambda (x) (set! count (+ count 2))))
            (define first (touch f 0 (lambda () 0)))
            (define second (touch f 1/1000 (lambda () 0)))
            (define answer (await f))
            (await (promise->future (.delayed host 0 0)))
            (if (and (= first 0) (= second 0)) (+ answer count) 0)
        """), "42")

    def test_timeouts_and_invalid_adapters_are_boundary_errors(self):
        for expression, message in [
            ("(touch (async 1) -1)", "invalid future timeout"),
            ("(touch (async 1) 0 '())", "expected a timeout thunk"),
            ("(touch (async 1) 0)", "future wait timed out"),
            ("(promise->future 42)", "native Promise or thenable"),
            ("(promise->future (js-global \"Math\"))", "native Promise or thenable"),
            ("(await-all (list (async (values 1 2))))", "expected one Scheme value"),
        ]:
            with self.subTest(expression=expression):
                self.assertIn(message, self.run_module(IMPORTS + f"""
                    (guard (e (else (error-object-message e))) {expression})
                """))

    def test_import_prefix_and_linked_macro(self):
        libraries = {("app", "task"): """
            (define-library (app task)
              (export work)
              (import (scheme base) (prefix (ocotillo futures) f:))
              (begin
                (define-syntax work (syntax-rules () ((_ x) (f:async (+ x 2)))))))
        """}
        self.assertEqual(self.run_module("""
            (import (scheme base) (app task) (only (srfi 290) await))
            (await (work 40))
        """, libraries=libraries), "42")

    def test_linked_initializer_waits_before_exporting(self):
        libraries = {("app", "task"): """
            (define-library (app task)
              (export answer)
              (import (scheme base) (srfi 290))
              (begin (define answer (await (async 42)))))
        """}
        self.assertEqual(self.run_module("""
            (import (scheme base) (app task)) answer
        """, libraries=libraries), "42")

    def test_exported_async_proc_returns_promise_only_when_suspended(self):
        self.assertEqual(self.run_module(IMPORTS + """
            (define (compute x)
              (+ x (await (promise->future (.delayed host 2)))))
            (define (identity x) x)
            42
        """, """
            import {compute, identity} from './entry.mjs';
            const p = compute(40n);
            console.log(p instanceof Promise, String(identity(42n)), String(await p));
        """, exports=("compute", "identity")), "true 42 42")

    def test_selective_runtime(self):
        plain = compile_javascript("(import (scheme base)) (+ 40 2)")
        self.assertEqual(plain, compile_javascript(
            "(import (scheme base) (srfi 290)) (+ 40 2)"))
        code = compile_javascript("(import (scheme base) (srfi 290)) (await (async 42))")
        self.assertIn("$futures", code)
        self.assertNotIn("$ffi", code)
        self.assertNotIn("$promises", code)
        with self.assertRaisesRegex(JavaScriptCompileError, "JavaScript library"):
            compile_javascript("(import (ocotillo scheduler)) (current-scheduler)")
