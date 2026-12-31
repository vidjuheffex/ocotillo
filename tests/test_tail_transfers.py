"""Live stack bounds and binding semantics at compilation boundaries."""

import sys
import unittest

from ocotillo.lang.module import Compiler
from ocotillo.runtime.control_runtime import ContinuationError


class TailTransfers(unittest.TestCase):
    def test_control_index_visits_operators_before_operands(self):
        from ocotillo.lang import cps, ir

        test = ir.CaseTest(ir.Variable("key"), [1, 2])
        call = ir.Call(
            ir.GlobalRef("f"), [ir.GlobalRef("x")], keywords=[("kw", ir.GlobalRef("y"))]
        )
        leaf = ir.Const(False)
        tree = ir.If(test, call, leaf)
        for _ in range(2000):
            tree = ir.Lambda([], None, tree)
        nodes = list(cps.children(tree))
        self.assertEqual(
            nodes[-6:],
            [test, call, call.function, call.arguments[0], call.keywords[0][1], leaf],
        )

    def test_live_depth(self):
        # Sample the whole stack, including the transitions between drivers.
        # Count every Scheme entry so an accidentally skipped loop cannot pass.
        cases = {
            "receiver": "(call/cc (lambda (k) @))",
            "apply": "(apply call-with-current-continuation (list (lambda (k) @)))",
            "values": "(call-with-values (lambda () (- n 1)) loop)",
            "escape": "(call/cc (lambda (k) (if (= n 1) (k 42) @)))",
            "case": "(case (- n 1) ((0) => loop) (else => loop))",
            "eval": "(eval (list 'loop (- n 1)) (interaction-environment))",
            "keyword": "(call/kw loop (- n 1) (next-step #t))",
            "rebound": "(target (- n 1))",
        }
        for mode in ("direct", "default", "selected", "generated"):
            for name, expr in cases.items():
                with self.subTest(mode=mode, name=name):
                    depths = []

                    def sample():
                        frame = sys._getframe()
                        depth = 0
                        while frame:
                            frame = frame.f_back
                            depth += 1
                        depths.append(depth)

                    compiler = Compiler()
                    compiler.env["sample"] = sample
                    base = "42"
                    if mode == "selected":
                        base = "(call/cc (lambda (k) (set! saved k) 42))"
                    body = expr.replace("@", "(loop (- n 1))")
                    formals = (
                        "lambda/kw (n (next-step))"
                        if name == "keyword"
                        else "lambda (n)"
                    )
                    source = f"""
                    (import (scheme base) (scheme eval) (scheme repl) (srfi 177))
                    (define saved #f)
                    (define (target x) x)
                    (define loop ({formals} (sample) (if (= n 0) {base} {body})))
                    (set! target (lambda (x) (loop x)))
                    """
                    if mode == "generated":
                        env = {"__name__": "replay", "sample": sample}
                        exec(compiler.run(source), env)
                    else:
                        evaluate = compiler._evaluate_direct if mode == "direct" else compiler.evaluate_source
                        evaluate(source, "<tail>")
                        env = compiler.env
                    peaks = []
                    for n in (8, 512):
                        depths.clear()
                        self.assertEqual(env["loop"](n), 42)
                        self.assertEqual(len(depths), n + (name != "escape"))
                        peaks.append(max(depths))
                    self.assertLessEqual(peaks[1], peaks[0] + 2)

    def test_control_alias_across_submissions(self):
        for primitive, call in (
            ("call/cc", "(cc (lambda (k) 10))"),
            ("values", "(cc 10)"),
            ("call-with-values", "(cc (lambda () 10) (lambda (x) x))"),
        ):
            with self.subTest(primitive=primitive):
                c = Compiler()

                def evaluate(text):
                    return c.evaluate_source(text, "<alias>")

                evaluate(
                    f"(import (scheme base)) (define saved #f) (define cc {primitive})"
                )
                evaluate(f"""(define (go)
                    (+ (call/cc (lambda (k) (set! saved k) 2)) {call}))""")
                self.assertEqual(evaluate("(go)"), 12)
                evaluate("(set! cc (lambda args 20))")
                self.assertEqual(evaluate("(saved 3)"), 23)
                self.assertEqual(evaluate("(go)"), 22)

    def test_selected_case_resume_and_replay(self):
        program = """
        (import (scheme base))
        (define saved #f)
        (define visits 0)
        (define (choose x)
          (case (begin (set! visits (+ visits 1)) x)
            ((#t 1.0) 'wrong)
            ((1) => (lambda (v) (+ v (call/cc (lambda (k) (set! saved k) 4)))))
            (else 0)))"""
        c = Compiler()
        env = {"__name__": "replay"}
        exec(c.run(program), env)
        for module in (c.env, env):
            self.assertEqual(module["choose"](1), 5)
            self.assertEqual(module["saved"](9), 10)
            self.assertEqual(module["saved"](41), 42)
            self.assertEqual(module["visits"], 1)

    def test_replacement_while_evaluating_an_operand(self):
        program = """
          (import (scheme base))
          (define (target x) (+ x 1))
          (define (replace x) (target (begin (set! target (lambda (y) 0)) x)))
          (define first (replace 41))
          (define second (replace 41))"""
        c = Compiler()
        replay = {"__name__": "fresh"}
        exec(c.run(program), replay)
        for env in (c.env, replay):
            self.assertEqual((env["first"], env["second"]), (42, 0))

    def test_replacement_in_a_later_submission(self):
        for persistent in (False, True):
            c = Compiler()

            def evaluate(text):
                return (c.evaluate_source if persistent else c._evaluate_direct)(text, "<repl>")

            evaluate("""(import (scheme base))
                        (define (target n) n)
                        (define (relay x) (target x))""")
            self.assertEqual(evaluate("(relay 1)"), 1)
            evaluate("(set! target (lambda (n) (if (= n 0) 42 (relay (- n 1)))))")
            self.assertEqual(evaluate("(relay 10000)"), 42)

    def test_operator_before_capture(self):
        c = Compiler()
        c.evaluate_source(
            "(import (scheme base)) (define op values) (define saved #f)", "<op>"
        )
        c.evaluate_source(
            """
          (define (go) (op (call/cc (lambda (k) (set! saved k) 12))))""",
            "<op>",
        )
        self.assertEqual(c.env["go"](), 12)
        c.evaluate_source("(set! op (lambda (x) 99))", "<op>")
        self.assertEqual(c.env["saved"](42), 42)
        self.assertEqual(c.env["go"](), 99)

    def test_eval_spliced_tail_and_values(self):
        program = """
          (import (scheme base) (scheme eval) (scheme repl))
          (define visits 0)
          (define (note) (set! visits (+ 1 visits)))
          (define (loop n)
            (if (= n 0) (values visits 2)
                (eval (list 'begin '(note) (list 'loop (- n 1)))
                      (interaction-environment))))
          (call-with-values (lambda () (loop 512)) +)"""
        self.assertEqual(Compiler().evaluate_source(program, "<eval>"), 514)

    def test_selected_keyword_replay(self):
        source = """
          (import (scheme base) (srfi 177) (ocotillo keywords))
          (define saved #f)
          (define/kw (kw x (add-this))
            (+ x (call/cc (lambda (k) (set! saved k) (or add-this 0)))))
          (define (start) (+ 1 (call/kw kw 10 (add-this 3))))
          (define (dynamic) (+ 2 (apply/kw kw 10 '((add-this . 4)))))"""
        c = Compiler()
        env = {"__name__": "replay"}
        exec(c.run(source), env)
        for module in (c.env, env):
            self.assertEqual(module["start"](), 14)
            self.assertEqual(module["saved"](31), 42)
            self.assertEqual(module["saved"](0), 11)
            self.assertEqual(module["dynamic"](), 16)
            self.assertEqual(module["saved"](30), 42)
            self.assertEqual(module["kw"](3), 3)
            self.assertEqual(module["kw"](3, add__this=4), 7)
            with self.assertRaises(TypeError):
                module["kw"](3, oops=1)
            with self.assertRaises(TypeError):
                module["kw"](3, 4)

    def test_live_escape_survives_tail_chain(self):
        c = Compiler()
        source = """
        (import (scheme base))
        (define saved #f)
        (define (loop n)
          (call/cc (lambda (k)
            (if (= n 5000) (set! saved k))
            (if (= n 0) (saved 40 2) (loop (- n 1))))))
        (call-with-values (lambda () (loop 5000)) +)
        """
        self.assertEqual(c._evaluate_direct(source, "<tail>"), 42)
        with self.assertRaises(ContinuationError):
            c.env["saved"](0)
