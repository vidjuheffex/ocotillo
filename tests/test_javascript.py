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

    def test_unsupported(self):
        for source in ("(car 1)", "1.5", "(lambda args args)"):
            with self.assertRaises(NotImplementedError):
                compile_expression(source)

    def test_no_evaluation(self):
        compile_expression("(define (loop) (loop)) (define x (loop)) x")
