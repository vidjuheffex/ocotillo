"""Measure live Python frames at every Scheme loop entry, without changing recursion limits."""

import sys

from ocotillo.lang.module import Compiler


FORMS = {
    "lambda": "@",
    "if-then": "(if #t @ 0)",
    "if-else": "(if #f 0 @)",
    "if-short": "(if #t @)",
    "cond": "(cond (#t 1 @))",
    "cond-else": "(cond (#f 0) (else 1 @))",
    "cond-arrow": "(cond ((- n 1) => loop))",
    "case": "(case 1 ((1) 1 @))",
    "case-else": "(case 1 ((2) 0) (else 1 @))",
    "case-arrow": "(case (- n 1) ((0) => loop) (else => loop))",
    "and": "(and #t @)",
    "or": "(or #f @)",
    "when": "(when #t 1 @)",
    "unless": "(unless #f 1 @)",
    "let": "(let ((i 1)) @)",
    "named-let": "(let inner ((i 1)) @)",
    "let*": "(let* ((i 1)) @)",
    "letrec": "(letrec ((i 1)) @)",
    "letrec*": "(letrec* ((i 1)) @)",
    "let-values": "(let-values (((i) (values 1))) @)",
    "let*-values": "(let*-values (((i) (values 1))) @)",
    "let-syntax": "(let-syntax ((m (syntax-rules () ((_ x) x)))) (m @))",
    "letrec-syntax": "(letrec-syntax ((m (syntax-rules () ((_ x) x)))) (m @))",
    "begin": "(begin 1 @)",
    "do": "(do () (#t 1 @))",
    "internal": "(let () (define i 1) @)",
    "case-lambda": "@",
    "apply": "(apply loop (list (- n 1)))",
    "call/cc": "(call/cc (lambda (k) @))",
    "saved": "(call/cc (lambda (k) (set! saved k) @))",
    "long-name": "(call-with-current-continuation (lambda (k) @))",
    "apply-cc": "(apply call/cc (list (lambda (k) @)))",
    "call-with-values": "(call-with-values (lambda () (- n 1)) loop)",
    "eval": "(eval (list 'loop (- n 1)) (interaction-environment))",
    "rebound": "(target (- n 1))",
    "keyword": "(call/kw loop (- n 1) (flag #t))",
    "control": "(+ 1 @)",
}


def source(name, size, capture):
    imports = {
        "case-lambda": "(scheme case-lambda)",
        "keyword": "(srfi 177)",
        "eval": "(scheme eval) (scheme repl)",
    }
    prefix = f"(import (scheme base) {imports.get(name, '')})"
    expr = FORMS[name].replace("@", "(loop (- n 1))")
    base = "0"
    if capture and name != "saved":
        prefix += "(define saved #f)"
        base = "(call/cc (lambda (k) (set! saved k) 0))"
    body = f"(sample n) (if (= n 0) {base} {expr})"
    proc = f"(define (loop n) {body})"
    if name == "saved":
        prefix += "(define saved #f)"
    if name == "keyword":
        proc = f"(define loop (lambda/kw (n (flag)) {body}))"
    if name == "case-lambda":
        proc = f"(define loop (case-lambda ((n) {body})))"
    if name == "rebound":
        prefix += "(define (target x) x)"
        proc += "(set! target (lambda (x) (loop x)))"
    return f"{prefix} {proc} (loop {size})"


def measure(name, size, capture):
    peak = visits = 0

    def sample(n):
        nonlocal peak, visits
        frame = sys._getframe()
        depth = 0
        while frame:
            depth += 1
            frame = frame.f_back
        peak = max(peak, depth)
        visits += 1

    compiler = Compiler()
    compiler.env["sample"] = sample
    try:
        answer = compiler.evaluate_source(source(name, size, capture), "<tail>")
        if answer != (size if name == "control" else 0) or visits != size + 1:
            return f"wrong({answer!r},{visits})"
        return str(peak)
    except RecursionError:
        return f"overflow@{visits}"
    except Exception as exc:
        return f"{type(exc).__name__}: {str(exc)[:65]}"


if __name__ == "__main__":
    print("case 8 64 512 4096")
    for key in FORMS:
        print(
            key,
            *(measure(key, n, "--capture" in sys.argv) for n in (8, 64, 512, 4096)),
            flush=True,
        )
