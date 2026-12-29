"""Cross-evaluation, collection and interop probes. No host libraries beyond Ocotillo."""

from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo.lang.module import Compiler
from ocotillo.runtime import ports


PROGRAMS = {
    "signed key": """(import (srfi 125))
      (define h (make-hash-table eqv?))
      (hash-table-set! h 0.0 10)
      (hash-table-set! h -0.0 20)
      (hash-table-size h)""",
    "cyclic lookup": """(import (srfi 69))
      (define a (list 1)) (define b (list 1 1))
      (set-cdr! a a) (set-cdr! (cdr b) b)
      (define h (make-hash-table equal?))
      (hash-table-set! h a 42)
      (hash-table-ref h b)""",
    "default mixed": """(import (srfi 128))
      (define cmp (make-default-comparator))
      (and (=? cmp 1 1.0) (= (comparator-hash cmp 1) (comparator-hash cmp 1.0)))""",
    "set mixed": """(import (srfi 113) (srfi 128))
      (set-size (set (make-default-comparator) 1 1.0 #t))""",
    "weak": """(import (srfi 125)) (make-hash-table eq? 'weak-keys)""",
    "capacity": """(import (srfi 125)) (hash-table-size (make-hash-table eq? 16))""",
    "eval": """(import (scheme eval) (scheme repl))
      (define saved #f)
      (+ 10 (eval '(call/cc (lambda (k) (set! saved k) 2)) (interaction-environment)))""",
    "keyword": """(import (srfi 177))
      (define saved #f)
      (define f (lambda/kw (x (y)) (call/cc (lambda (k) (set! saved k) (+ x y)))))
      (+ 10 (call/kw f 1 (y 1)))""",
    "selected case": """(define saved #f)
      (define (f x) (case x ((1) 42) (else (call/cc (lambda (k) (set! saved k) 0)))))
      (f 1)""",
    "normal": """(define saved #f)
      (+ 10 (call/cc (lambda (k) (set! saved k) 2)))""",
    "local replacement": """(define saved #f)
      (define op call/cc)
      (define (run) (+ (call/cc (lambda (k) (set! saved k) 2)) (op (lambda (k) 10))))
      (set! op (lambda (f) 20)) (run)""",
    "indirect capture": """(define saved #f)
      (define op (lambda (f) (f #f)))
      (define (run) (+ 10 (op (lambda (k) (set! saved k) 2))))
      (set! op call/cc) (run)""",
    "literal control": """(import (scheme inexact))
      (and (infinite? (/ 1.0 -0.0)) (negative? (/ 1.0 -0.0))
           (positive? (/ 1.0 0.0)) (eqv? 0.0 -0.0))""",
}


class Foreign:
    def __add__(self, other):
        return 73

    def __eq__(self, other):
        return True


class Subint(int):
    pass


def run(name, program):
    compiler = Compiler()
    compiler.env.update(obj=Foreign(), sub=Subint(3))
    answers = []
    try:
        for text in ["(import (scheme base)) " + program] + (
            ["(saved 7)", "(saved 9)"]
            if "saved" in program and name != "selected case"
            else []
        ):
            answers.append(str(compiler.evaluate_source(text, "<boundary>")))
    except Exception as exc:
        answers.append(f"{type(exc).__name__}: {str(exc)[:100]}")
    print(name, *answers, sep=" | ", flush=True)


if __name__ == "__main__":
    for primitive, call in (
        ("call/cc", "(cc (lambda (k) 10))"),
        ("values", "(cc 10)"),
        ("call-with-values", "(cc (lambda () 10) (lambda (x) x))"),
    ):
        c = Compiler()
        forms = [
            f"(import (scheme base)) (define saved #f) (define cc {primitive})",
            f"(define (go) (+ (call/cc (lambda (k) (set! saved k) 2)) {call}))",
            "(go)",
            "(set! cc (lambda args 20))",
            "(go)",
        ]
        print(
            "separate submissions",
            primitive,
            [c.evaluate_source(s, "<cc>") for s in forms],
        )
    for key, source in PROGRAMS.items():
        run(key, source)
    for expression in (
        "(+ obj 1)",
        "(= obj 1)",
        "(if obj 1 2)",
        "(number? sub)",
        "(integer? sub)",
        "(exact? sub)",
        "(eqv? sub 3)",
    ):
        run(expression, expression)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "capture.scm"
        path.write_text("(call/cc (lambda (k) (set! saved k) 2))")
        run(
            "load",
            f'(import (scheme load)) (define saved #f) (load "{path.as_posix()}")',
        )
    port = StringIO("ab")
    print(
        "peek, host read, Scheme read",
        ports.peek_char(port),
        port.read(1),
        ports.read_char(port),
    )
