"""Exercise the same Fetch API on native JavaScript without Python or FFI."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fetch_fixture import fetch_server

from ocotillo import compile_javascript
from ocotillo.lang.module import Compiler

IMPORTS = "(import (scheme base) (ocotillo fetch) (ocotillo futures) (srfi 180))\n"


@unittest.skipUnless(shutil.which("node"), "requires Node.js")
class JavaScriptFetchTests(unittest.TestCase):
    def run_module(self, body, *, imports=IMPORTS, libraries=None, ready=True):
        with fetch_server() as (origin, release, _), TemporaryDirectory() as directory:
            if ready:
                release()
            source = imports + f"\n(define origin {json.dumps(origin)})\n" + body
            path = Path(directory, "entry.mjs")
            path.write_text(compile_javascript(source, libraries=libraries))
            result = subprocess.run(
                ["node", "--input-type=module", "-e",
                 "import value from './entry.mjs'; console.log(String(value));"],
                cwd=directory, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

    def test_same_scheme_source_on_python_and_javascript(self):
        body = """
            (define (load url) (response-json (fetch url)))
            (define data (load (string-append origin "/level")))
            (define r (make-request (string-append origin "/echo")
                '((method . "POST") (body . "hello"))))
            (if (and (= (cdr (car data)) 4)
                     (= (vector-ref (cdr (car (cdr data))) 1) 2)
                     (string=? (response-text (fetch r)) "hello")
                     (request-body-used? r))
                42 0)
        """
        with fetch_server() as (origin, release, _):
            release()
            compiler = Compiler()
            compiler.bootstrap()
            value = compiler.evaluate_source(
                IMPORTS + f"(define origin {json.dumps(origin)})\n" + body, "<fetch-parity>")
            self.assertEqual(value, 42)
        self.assertEqual(self.run_module(body), "42")

    def test_native_fetch_and_buffered_json(self):
        self.assertEqual(self.run_module("""
            (define r (fetch (string-append origin "/level")))
            (define clone (response-clone r))
            (define data (response-json r))
            (if (and (response? r) (response-ok? r)
                     (= (response-status r) 200)
                     (response-body-used? r)
                     (not (response-body-used? clone))
                     (string=? (headers-ref (response-headers r) "x-item") "one, two")
                     (string=? (response-url r) (string-append origin "/level")))
                (+ (cdr (car data)) (vector-ref (cdr (car (cdr data))) 1))
                0)
        """), "6")

    def test_concurrent_requests_use_native_event_loop(self):
        self.assertEqual(self.run_module("""
            (define a (async (response-text (fetch (string-append origin "/together/a")))))
            (define b (async (response-text (fetch (string-append origin "/together/b")))))
            (define c (async (response-text (fetch (string-append origin "/together/c")))))
            (define rs (await-all (list a b c)))
            (string-append (car rs) (car (cdr rs)) (car (cdr (cdr rs))))
        """), "abc")

    def test_request_options_snapshot_and_clone(self):
        self.assertEqual(self.run_module("""
            (define h (make-headers '(("X-Thing" . "one") ("X-Thing" . "two"))))
            (define r (make-request (string-append origin "/echo")
              `((method . "post") (headers . ,h) (body . #u8(65 66)))))
            (headers-set! h "x-thing" "other")
            (define copy (request-clone r))
            (define data (request-bytevector copy))
            (if (and (request? r) (string=? (request-method r) "POST")
                     (string=? (headers-ref (request-headers r) "x-thing") "one, two")
                     (request-body-used? copy) (not (request-body-used? r))
                     (bytevector? data) (= (bytevector-length data) 2))
                (string-append (response-text (fetch r))
                    (if (request-body-used? r) "" "not-used"))
                "bad")
        """), "AB")

    def test_http_errors_and_empty_body(self):
        self.assertEqual(self.run_module("""
            (define r (fetch (string-append origin "/missing")))
            (define empty (fetch (string-append origin "/empty")))
            (if (and (= (response-status r) 404) (not (response-ok? r))
                     (not (response-body empty))
                     (= (bytevector-length (response-bytevector empty)) 0))
                (response-text r) "bad")
        """), "missing")

    def test_explicit_boundaries_and_body_ownership(self):
        self.assertEqual(self.run_module("""
            (define r (fetch (string-append origin "/level")))
            (define port-error (guard (e (else (error-object-message e))) (response-body r)))
            (define header-error
              (guard (e (else (error-object-message e)))
                (headers-set! (response-headers r) "x" "y")))
            (response-text r)
            (if (guard (e ((fetch-error? e) #t)) (response-text r) #f)
                (string-append port-error "|" header-error) "bad")
        """), "Fetch binary input ports are not supported by the JavaScript target; "
              "use text, bytevector, JSON or form-data consumers|fetched response headers are immutable")

    def test_dynamic_parameters_and_size_limit(self):
        self.assertEqual(self.run_module("""
            (define failed
              (parameterize ((fetch-max-response-bytes 1))
                (guard (e ((fetch-error? e) #t))
                  (response-text (fetch (string-append origin "/level"))) #f)))
            (define unsupported
              (parameterize ((fetch-redirect-limit 3))
                (guard (e ((fetch-error? e) #t))
                  (fetch (string-append origin "/level")) #f)))
            (if (and failed unsupported (not (fetch-max-response-bytes))
                     (= (fetch-redirect-limit) 20)) 42 0)
        """), "42")

    def test_redirect_modes_transport_failure_and_clone_error(self):
        self.assertEqual(self.run_module("""
            (define manual (fetch (string-append origin "/r/302") '((redirect . manual))))
            (define followed (fetch (string-append origin "/r/302")))
            (define failed (guard (e ((fetch-error? e) #t))
                (fetch (string-append origin "/r/302") '((redirect . error))) #f))
            (define transport (guard (e ((fetch-error? e) #t))
                (fetch (string-append origin "/disconnect")) #f))
            (response-text followed)
            (if (and failed transport (= (response-status manual) 302)
                     (response-redirected? followed)
                     (guard (e ((fetch-error? e) #t)) (response-clone followed) #f))
                42 0)
        """), "42")

    def test_shared_one_shot_upload_and_option_override(self):
        self.assertEqual(self.run_module("""
            (define r (make-request (string-append origin "/echo")
                '((method . "POST") (body . "original"))))
            (define copy (request-clone r))
            (define override (response-text (fetch r '((body . "new")))))
            (define still-unused (not (request-body-used? r)))
            (define original (response-text (fetch r)))
            (if (and still-unused (request-body-used? r)
                     (guard (e ((fetch-error? e) #t)) (request-clone r) #f)
                     (guard (e ((fetch-error? e) #t)) (fetch r) #f))
                (string-append override ":" original ":" (request-text copy)) "bad")
        """), "new:original:original")

    def test_abort_error_and_signal_combination(self):
        self.assertEqual(self.run_module("""
            (define c (make-abort-controller))
            (define s (abort-signal-any (list (abort-controller-signal c)
                                            (abort-signal-timeout 0))))
            (if (and (abort-signal? s) (abort-signal-aborted? s)
                 (guard (e ((and (abort-error? e) (timeout-error? e) (fetch-error? e)) #t))
                    (fetch (string-append origin "/level") `((signal . ,s))) #f))
                42 0)
        """), "42")

    def test_live_timeout_during_body(self):
        self.assertEqual(self.run_module("""
            (define s (abort-signal-timeout 1))
            (define r (fetch (string-append origin "/wait-body") `((signal . ,s))))
            (guard (e ((and (abort-error? e) (timeout-error? e)) 42))
                (response-text r) 0)
        """, ready=False), "42")

    def test_json_exact_values_duplicate_keys_and_errors(self):
        self.assertEqual(self.run_module(r'''
            (define (parse s) (request-json
              (make-request origin `((method . "POST") (body . ,s)))))
            (define x (parse "{\"a\":9007199254740993,\"a\":[null]}"))
            (if (and (= (cdr (car x)) 9007199254740993)
                     (json-null? (vector-ref (cdr (car (cdr x))) 0))
                     (let ((out (open-output-string)))
                       (json-write x out)
                       (equal? x (parse (get-output-string out))))
                     (guard (e ((json-error? e) #t)) (parse "[\"\\uD800\"]") #f)
                     (guard (e ((json-error? e) #t)) (parse "1e999") #f)
                     (parameterize ((json-nesting-depth-limit 1))
                       (and (guard (e ((json-error? e) #t)) (parse "[[]]") #f)
                            (guard (e ((json-error? e) #t))
                              (json-read (open-input-string "[[]]")) #f))))
                42 0)
        '''), "42")

    def test_form_data_snapshot_and_round_trip(self):
        self.assertEqual(self.run_module("""
            (define f (make-form-data))
            (form-data-append! f "a" "one")
            (form-data-append! f "a" "two")
            (form-data-append! f "file" (make-form-file "a.txt" #u8(65 66) "text/plain"))
            (define r (make-request origin `((method . "POST") (body . ,f))))
            (form-data-set! f "a" "changed")
            (define result (request-form-data r))
            (define file (form-data-ref result "file"))
            (if (and (form-data? result) (form-file? file)
                     (string=? (form-file-name file) "a.txt")
                     (= (bytevector-length (form-file-bytevector file)) 2))
                (string-append (form-data-ref result "a")
                  (car (cdr (form-data-values result "a")))) "bad")
        """), "onetwo")

    def test_facade_prefix_linked_library_and_shared_parameter(self):
        libraries = {("app", "net"): """
            (define-library (app net)
              (export load fetch-max-response-bytes)
              (import (scheme base) (prefix (srfi 291) f:))
              (begin
                (define fetch-max-response-bytes f:fetch-max-response-bytes)
                (define (load url) (f:response-text (f:fetch url)))))
        """}
        self.assertEqual(self.run_module("""
            (parameterize ((fetch-max-response-bytes 1))
                (if (= (f:fetch-max-response-bytes) 1)
                    (guard (e ((f:fetch-error? e) 42))
                        (load (string-append origin "/level")) 0) 0))
        """, imports="(import (scheme base) (app net) (prefix (ocotillo fetch) f:))",
            libraries=libraries), "42")

    def test_selective_runtime_and_diagnostics(self):
        normal = compile_javascript("(import (scheme base)) (+ 40 2)")
        self.assertEqual(normal, compile_javascript(
            "(import (scheme base) (ocotillo fetch) (srfi 291)) (+ 40 2)"))
        code = compile_javascript('(import (scheme base) (ocotillo fetch)) (fetch "https://example.com")')
        self.assertIn("globalThis.fetch", code)
        self.assertNotIn("const $ffi", code)
        self.assertNotIn("const $futures", code)
        standalone = compile_javascript(
            '(import (scheme base) (srfi 180)) (json-read (open-input-string "42"))')
        self.assertNotIn("globalThis.fetch", standalone)
        self.assertNotIn("$jsonwrite", standalone)
        self.assertNotIn("await ", standalone)
        self.assertNotIn("$jsonevents", code)
