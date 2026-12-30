import shutil
import subprocess
import unittest

from ocotillo.lang.javascript import compile_expression
from ocotillo.lang.module import Compiler


class JavascriptTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_matches_python(self):
        for source in (
            "(if 0 1 2)",
            "(if #f 1 2)",
            "(let ((x 5)) (let ((x (+ x 1))) (* x x)))",
            "(define (fact n) (if (= n 0) 1 (* n (fact (- n 1))))) (fact 30)",
            "(let loop ((i 10)) (if (< i 1) i (loop (- i 1))))",
            "(let-syntax ((twice (syntax-rules () ((_ x) (+ x x))))) (twice 9))",
            """(define counter
                 (let ((x 0)) (lambda () (set! x (+ x 1)) x)))
               (counter) (counter)""",
        ):
            with self.subTest(source=source):
                compiler = Compiler()
                compiler.bootstrap()
                expected = compiler.evaluate_source(source, "<test>")
                js = compile_expression(source)
                result = subprocess.check_output(
                    ["node", "-e", f"console.log(String({js}))"], text=True, timeout=5
                )
                self.assertEqual(result.strip(), str(expected))

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_base_numeric_conversions(self):
        for source, unused in [('(number->string 42)', '$parsenumber'),
                               ('(string->number "42")', '$formatnumber')]:
            js = compile_expression(f"(import (scheme base)) {source}")
            self.assertNotIn(unused, js)
            result = subprocess.check_output(
                ["node", "-e", f"console.log(String({js}))"], text=True, timeout=5
            )
            self.assertEqual(result.strip(), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_extended_numeric_reader(self):
        js = compile_expression("""
          (import (scheme base))
          (and (= (string->number "3@0") 3)
               (= (string->number "2@0.0") 2.0+0.0i)
               (not (string->number "#x#b10"))
               (not (string->number "#e+inf.0"))
               (not (string->number "#e1e999999999"))
               (eqv? (string->number "#i1/8") 0.125)
               (string=? (number->string (string->number "1/3-0.0i"))
                         "0.3333333333333333-0.0i")
               (eqv? (string->number (number->string -1.0-0.0i)) -1.0-0.0i))""")
        subprocess.run(["node", "-e", f"if (({js})!==true) process.exit(1)"],
                       check=True, timeout=5)

    def test_unsupported(self):
        for source in ("(import (scheme file)) 1", "(eval 1)", "(import (scheme base)) (unknown 2)"):
            with self.assertRaises(NotImplementedError):
                compile_expression(source)

    def test_no_evaluation(self):
        compile_expression("(define (loop) (loop)) (define x (loop)) x")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_tail_and_collections(self):
        cases = [
            ("((lambda (a . args) (+ a (car args))) 40 2)", "42"),
            ("(exact 0.125)", "1/8"),
            ("(inexact 1/4)", "0.25"),
            ("(if (= 1/10 0.1) 0 1)", "1"),
            ("(if (number? 1+2i) 1 0)", "1"),
            ("""(define saved #f)
                (define answer (+ 1 (call/cc (lambda (k) (set! saved k) 0))))
                (if (< answer 5) (saved answer) answer)""", "5"),
            ("(call-with-current-continuation (lambda (k) (apply + (list 1/2 1/4))))", "3/4"),
            ("(call/cc (lambda (k) (let loop ((n 100000)) (if (= n 0) (k 42) (loop (- n 1))))))", "42"),
            ("(+ 1/3 (/ 1 6))", "1/2"),
            ("(* 1/2 3.0)", "1.5"),
            ("(/ 3+4i 1+2i)", "11/5-2/5i"),
            ("(import (scheme base) (scheme complex)) (imag-part (* 1+2i 3+4i))", "10"),
            ("(if (exact? (/ 1 3)) 1 0)", "1"),
            ("(+ 2 (call/cc (lambda (k) (+ 10 (k 40)))))", "42"),
            ("""(let ((save #f))
                 (let ((n (call/cc (lambda (k) (set! save k) 0))))
                   (if (< n 10000) (save (+ n 1)) n)))""", "10000"),
            ("(call/cc (lambda (k) (car (map k (list 42)))))", "42"),
            ("""(define (step n) (if (= n 0) 9 (apply step (list (- n 1)))))
                (step 100000)""", "9"),
            ("(car (map + '(2 3) '(4 5)))", "6"),
            ("(let loop ((n 150000)) (if (= n 0) 42 (loop (- n 1))))", "42"),
            ("""(define (a n) (if (= n 0) 5 (b (- n 1))))
                (define (b n) (a (- n 1))) (a 100000)""", "5"),
            ("""(define (run f n) (if (= n 0) 7 (f f (- n 1))))
                (run run 100000)""", "7"),
            ("(car (reverse (append '(1 2) (list 3 4))))", "4"),
            ("(let ((p (cons 1 2))) (set-car! p 9) (car p))", "9"),
            ("(length (map (lambda (x) (+ x 1)) '(1 2 3)))", "3"),
            ("(vector-ref (list->vector (vector->list #(2 4 6))) 1)", "4"),
            ("(let ((v (make-vector 2 0))) (vector-set! v 1 8) (vector-ref v 1))", "8"),
            ('(string-length "a🌵b")', "3"),
            (r'(let ((s (string-copy "a🌵b"))) (string-set! s 1 #\z) s)', "azb"),
            ('(string-append (substring "a🌵b" 1 2) "c")', "🌵c"),
            ("""(import (only (scheme base) list)
                        (rename (only (scheme base) car) (car first)))
                (first (list 13))""", "13"),
            ('''(import (scheme base) (prefix (scheme char) c:))
                (c:string-upcase "hello")''', "HELLO"),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                js = compile_expression(source)
                result = subprocess.check_output(
                    ["node", "-e", f"console.log(String({js}))"], text=True, timeout=5
                )
                self.assertEqual(result.strip(), expected)

    def test_excluded_binding(self):
        with self.assertRaises((NotImplementedError, SyntaxError)):
            compile_expression("(import (except (scheme base) car)) (car '(1))")

    def test_small_output(self):
        self.assertNotIn("$pair", compile_expression("(+ 1 2)"))

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_link_library(self):
        libraries = {
            ("app", "my-data"): """(define-library (app my-data)
                (export (rename items values-list))
                (import (scheme base))
                (begin (define items (list 1 2))))""",
            ("app", "logic"): """(define-library (app logic)
                (export change)
                (import (scheme base) (app my-data))
                (begin (define (change x) (set-car! values-list x))))""",
        }
        js = compile_expression("""
            (import (scheme base) (prefix (app logic) app:) (app my-data))
            (app:change 42)
            (car values-list)""", libraries=libraries)
        result = subprocess.check_output(
            ["node", "-e", f"console.log(String({js}))"], text=True, timeout=5
        )
        self.assertEqual(result.strip(), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_control_across_library_calls(self):
        libraries = {
            ("app", "capture"): """(define-library (app capture)
                (export (rename take save) twice)
                (import (rename (scheme base) (call/cc cc)))
                (begin
                  (define (take receiver) (cc receiver))
                  (define-syntax twice
                    (syntax-rules () ((_ x) (call-with-values
                      (lambda () (values x x)) +))))))""",
        }
        js = compile_expression("""
            (import (except (scheme base) call/cc call-with-values values)
                    (prefix (app capture) app:))
            (define saved #f)
            (define (again x) (saved x))
            (let ((x (app:save (lambda (k) (set! saved k) 0))))
              (if (= x 0) (again 21) (app:twice x)))""", libraries=libraries)
        result = subprocess.check_output(
            ["node", "-e", f"console.log(String({js}))"], text=True, timeout=5
        )
        self.assertEqual(result.strip(), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_initializer_capture_cannot_replace_program_result(self):
        libraries = {
            ("app", "bad"): """(define-library (app bad)
              (export saved)
              (import (scheme base))
              (begin (define saved (call/cc (lambda (k) k)))))""",
        }
        js = compile_expression("(import (app bad)) (saved 1)", libraries=libraries)
        probe = f"(()=>{{try{{return String({js})}}catch(e){{return e.message}}}})()"
        result = subprocess.check_output(
            ["node", "-e", f"console.log({probe})"], text=True, timeout=5
        )
        self.assertEqual(result.strip(), "continuation crossed library initialization")

    def test_shared_lowering_and_direct_fallback(self):
        from unittest.mock import patch

        from ocotillo.lang import cps

        with patch.object(cps, "lower", wraps=cps.lower) as lower:
            direct = compile_expression("(let ((call/cc (lambda (n) n))) (call/cc 42))")
            self.assertNotIn("$control", direct)
            lower.assert_not_called()
            compile_expression("(call/cc (lambda (k) (k 42)))")
            lower.assert_called_once()

    def test_excluded_control_and_store(self):
        for source in ("(import (except (scheme base) call/cc)) (call/cc (lambda (k) 42))",
                       "(call/cc (lambda (k) (set! values k)))"):
            with self.assertRaises((NotImplementedError, SyntaxError)):
                compile_expression(source)

    def test_cycle(self):
        source = "(define-library (app cycle) (import (app cycle)))"
        with self.assertRaises(ImportError):
            compile_expression("(import (app cycle)) 0", libraries={("app", "cycle"): source})

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_discover_exported_macro(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as root:
            path = Path(root) / "app" / "math.sld"
            path.parent.mkdir()
            path.write_text("""(define-library (app math)
              (export (rename double twice))
              (import (scheme base))
              (begin
                (define (helper n) (+ n n))
                (define-syntax double (syntax-rules () ((_ x) (helper x))))))""")
            js = compile_expression("""
              (import (scheme base) (prefix (only (app math) twice) math:))
              (define (helper n) 99)
              (math:twice 21)""", library_path=[root])
            result = subprocess.check_output(
                ["node", "-e", f"console.log(String({js}))"], text=True, timeout=5
            )
            self.assertEqual(result.strip(), "42")
