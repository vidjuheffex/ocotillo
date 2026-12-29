"""One expression per line, isolated environments. Node is optional."""

import inspect
import shutil
import subprocess

from ocotillo.lang.module import Compiler


CASES = r"""
(= #t 1)
(= "abc" "abc")
(+ "a" "b")
(* "a" 3)
(+ #t 1)
(equal? #t 1)
(eqv? #f 0)
(< "a" "b")
(< 1 2 1)
(let ((x 0)) (< 2 1 (begin (set! x 1) 3)) x)
(case -0.0 ((0.0) 1) (else 2))
(apply = (list #t 1))
(apply + (list #t 1))
(= 1 1.0)
(begin 1/2 (= 1 1.0))
(+ 1 1.0)
(begin 1/2 (+ 1 1.0))
(= 1.0 1.0)
(= 1 1.0 1)
(= 1/10 0.1)
(= 1.0+0.0i 1.0)
(eqv? 1.0+0.0i 1.0)
(eqv? 1 1.0)
(equal? 1 1.0)
(eq? #t 1)
(eqv? 0.0 -0.0)
(equal? 0.0 -0.0)
(= 0.0 -0.0)
(/ 1.0 -0.0)
(= +nan.0 +nan.0)
(eqv? +nan.0 +nan.0)
(= +inf.0 +inf.0)
(max +nan.0 2)
(max 2 +nan.0)
(min 2 +nan.0)
(integer? +inf.0)
(rational? +nan.0)
(real? 3.0+0.0i)
(integer? 3+0i)
(= 1/2 0.5)
(eqv? 1/2 0.5)
(= 1+2i 1.0+2.0i)
(= 9007199254740993 9007199254740992.0)
(= (exact 0.1) 1/10)
(exact #t)
(inexact #f)
(exact? #t)
(integer? #t)
(number? #t)
(zero? #f)
(odd? #t)
(abs #t)
(floor-quotient -5.0 2)
(truncate-remainder -5 2)
(floor-quotient 3/2 1)
(floor-quotient 4/2 2)
(floor-quotient #t 1)
(floor-quotient 1 0)
(floor-quotient 1.0 0.0)
(quotient 7.0 2)
(floor-quotient 1+0i 1)
(floor-quotient 3.0+0.0i 2)
(eqv? 1+2i 1.0+2.0i)
(integer? 3.0+0.0i)
(let ((a (make-vector 1 #f))) (eq? a a))
(let ((s (string-copy "hi"))) (eqv? s s))
(let ((s (string-append "a" "b"))) (eqv? s (string-append "a" "b")))
(if 0 1 2)
(if "" 1 2)
(if '() 1 2)
(if '#() 1 2)
(not 0)
(or 0 3)
(and '() 3)
(vector-ref #(7 8) -1)
(vector-ref #(7 8) #t)
(string-ref "ab" -1)
(bytevector-u8-ref #u8(7 8) -1)
(list-ref '(7 8) -1)
(let ((v (vector 1))) (vector-set! v -1 4) (vector-ref v 0))
(let ((v '#(1))) (vector-set! v 0 4) (vector-ref v 0))
(let ((v '(1))) (set-car! v 4) (car v))
(let ((s "ab")) (string-set! s 0 #\x) s)
(eqv? (string-copy "a") (string-copy "a"))
(eq? (make-string 1 #\a) (make-string 1 #\a))
(eq? (vector 1) (vector 1))
(eq? 'abc (string->symbol "abc"))
(equal? '(1 2) '(1.0 2))
(let ((a (list 1)) (b (list 1 1))) (set-cdr! a a) (set-cdr! (cdr b) b) (equal? a b))
(let ((a (vector 0)) (b (vector 0))) (vector-set! a 0 a) (vector-set! b 0 b) (equal? a b))
(call-with-values (lambda () (values)) (lambda args (length args)))
(call-with-values (lambda () (values 2 3)) +)
(let-values (((x y) (values 1 2))) (+ x y))
(guard (e (else 77)) (vector-ref #(1) -1))
(guard (e (else 77)) (/ 1 0))
(guard (e (else 77)) (car 1))
(guard (e (else 77)) (error "test"))
(let loop ((n 20000)) (if (= n 0) 42 (call/cc (lambda (k) (loop (- n 1))))))
(let loop ((n 20000)) (if (= n 0) 42 (apply loop (list (- n 1)))))
(let loop ((n 20000)) (if (= n 0) 42 (call-with-values (lambda () (- n 1)) loop)))

""".strip().splitlines()


def attempt(fn):
    try:
        return str(fn()).replace("\n", " ")[:100]
    except Exception as exc:
        return type(exc).__name__ + ": " + str(exc).split("\n")[0][:75]


def default(expr):
    return Compiler().evaluate_source("(import (scheme base)) " + expr, "<audit>")


def escape_only(expr):
    return Compiler().evaluate_source(
        "(import (scheme base)) " + expr, "<audit>", persistent=False
    )


def generated(expr):
    source = Compiler().run("(import (scheme base)) (define result " + expr + ")")
    fresh = {"__name__": "audit"}
    exec(source, fresh)
    return fresh["result"]


def selected(expr):
    from ocotillo.lang.python_cps import compile_module

    env, chosen = compile_module(
        f"(define (run) (let ((cc call/cc)) (cc (lambda (unused) {expr}))))"
    )
    assert "run" in chosen
    return env["run"]()


def node(expr):
    from ocotillo.lang.javascript import compile_expression

    js = compile_expression(expr)
    program = f"try {{console.log(String({js}))}} catch (e) {{ console.log(e.name, e.message) }}"
    result = subprocess.run(
        ["node", "-e", program], capture_output=True, text=True, timeout=5
    )
    return (
        result.stdout.strip()
        if result.returncode == 0
        else f"node exit {result.returncode}"
    )


if __name__ == "__main__":
    targets = [default, generated]
    if "persistent" in inspect.signature(Compiler.evaluate_source).parameters:
        targets.extend((escape_only, selected))
        if shutil.which("node"):
            targets.append(node)
    for expression in CASES:
        print(
            expression,
            *(attempt(lambda f=f: f(expression)) for f in targets),
            sep="\t",
            flush=True,
        )
