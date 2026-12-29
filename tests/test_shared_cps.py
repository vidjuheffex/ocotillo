"""Semantic and routing checks for the private shared control pass.

Use persistent=False for the SRFI 64 harness around already compiled entries.
Each assertion starts a separate call. Capturing the harness itself would
repeat the subsequent assertions each time they invoke a saved continuation.
"""

import unittest

from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import compile_module
from ocotillo.runtime.control_runtime import ContinuationError


class SharedControl(unittest.TestCase):
    def test_outer_loop_return_sites(self):
        from unittest.mock import patch

        from benchmarks.shared_cps.compare import COLD
        from ocotillo.lang import cps, python_cps

        def plan(source, **options):
            with patch.object(python_cps, "_compile", wraps=python_cps._compile) as emit:
                compile_module(source, regions=False, **options)
            # Inspect the named let after the initial operands are bound.
            for call in emit.call_args_list:
                node = call.args[0].body
                while isinstance(node, cps.Resume) and isinstance(node.continuation, cps.Join):
                    node = node.continuation.body
                if isinstance(node, cps.Transfer) and isinstance(node.operator, cps.Function):
                    return node.operator.body
            self.fail("missing named let")

        loop = plan(COLD)
        self.assertIsInstance(loop, cps.TailLoop)
        self.assertEqual(loop.calls, 1)
        for option in ("compact", "loops", "outer"):
            self.assertNotIsInstance(plan(COLD, **{option: False}), cps.TailLoop)
        rebound = COLD + "(define (replace x) (set! left x))"
        self.assertNotIsInstance(plan(rebound), cps.TailLoop)
        mutable = COLD.replace("(loop (+ i 1)", "(loop (begin (set! i (+ i 1)) i)")
        self.assertNotIsInstance(plan(mutable), cps.TailLoop)

    def test_outer_loop_midpoint_escape(self):
        from benchmarks.shared_cps.outer import workload

        env, _ = compile_module(workload("(= i 250)"), regions=False)
        result = Compiler(env).evaluate_source("""
          (import (srfi 64))
          (test-begin "outer loop re-entry")
          (define runner (test-runner-current))
          (test-equal 124750 (run))
          (define original saved)
          (test-equal 500 visits)
          (test-equal 124501 (original 1))
          (test-equal 749 visits)
          (test-equal 124750 (run))
          (test-equal 124503 (original 3))
          (test-equal 124499 (saved -1))
          (test-equal 1747 visits)
          (test-end "outer loop re-entry")
          (test-runner-fail-count runner)""", "<outer-loop>", persistent=False)
        self.assertEqual(result, 0)

    def test_outer_loop_distinct_sites_and_depth_fallback(self):
        from unittest.mock import patch

        source = """
          (define saved #f)
          (define value 1)
          (define (work n)
            (set! value (+ value 1))
            (if (= n 5) (call/cc (lambda (k) (set! saved k) n)) n))
          (define (run)
            (let loop ((i 0) (a 3) (b 7))
              (if (= i 9) (- a b)
                  (if (< i 3)
                      (loop (+ i 1) b (+ value (work a)))
                      (loop (+ i 1) b (- a (work i)))))))"""
        def outcomes(outer, limit):
            with patch("ocotillo.lang.python_cps._SEGMENT_DEPTH", limit):
                env, _ = compile_module(source, regions=False, outer=outer)
            result = env["run"]()
            self.assertEqual(env["value"], 10)
            resume = env["saved"]
            return result, resume(4), resume(20), env["value"]

        reference = outcomes(False, 24)
        self.assertEqual(reference[-1], 16)
        self.assertEqual(outcomes(True, 24), reference)
        self.assertEqual(outcomes(True, 0), reference)

    def test_outer_loop_dynamic_reentry_with_pending_returns(self):
        source = """
          (define saved #f)
          (define p (make-parameter 1))
          (define seen 0)
          (define (walk n)
            (if (< n 0)
                (parameterize ((p 10))
                  (dynamic-wind (lambda () (set! seen (+ seen (p))))
                    (lambda () (+ (p) (call/cc (lambda (k) (set! saved k) 1))))
                    (lambda () (set! seen (+ seen (p))))))
                (if (= n 0) 0 (- n (walk (- n 2))))))
          (define (run)
            (let loop ((i 0) (sum 0))
              (if (= i 6) sum (loop (+ i 1) (+ sum (walk i))))))"""
        for outer in (False, True):
            env, _ = compile_module(source, regions=False, outer=outer)
            self.assertEqual(env["run"](), -1)
            resume = env["saved"]
            self.assertEqual(resume(2), -2)
            self.assertEqual(resume(5), -5)
            self.assertEqual(env["seen"], 100)
            self.assertEqual(env["p"](), 1)

    def test_outer_loop_avoids_reusing_captured_locals(self):
        env, _ = compile_module("""
          (define saved #f)
          (define first #f)
          (define (run)
            (let loop ((i 0))
              (if (= i 0)
                  (begin (set! first (lambda () i)) (loop (+ i 1)))
                  (if (= i 5000)
                      (call/cc (lambda (k) (set! saved k) 42))
                      (loop (+ i 1))))))""", regions=False)
        self.assertEqual(env["run"](), 42)
        self.assertEqual(env["saved"](10), 10)
        self.assertEqual(env["first"](), 0)

    def test_repeated_capture_after_loop_exit(self):
        env, _ = compile_module("""
          (define a #f)
          (define b #f)
          (define (walk n)
            (if (= n 0)
                (+ (call/cc (lambda (k) (set! a k) 2))
                   (call/cc (lambda (k) (set! b k) 3)))
                (- n (walk (- n 1)))))""")
        self.assertEqual(env["walk"](3), -3)
        first, second = env["a"], env["b"]
        # Each visit through the first point replaces b. The earlier b retains
        # its own left addend and the same pending subtraction chain.
        self.assertEqual(first(20), -21)
        self.assertEqual(second(30), -30)
        self.assertEqual(env["b"](30), -48)
        self.assertEqual(first(200), -201)
        self.assertEqual(second(30), -30)
        self.assertEqual(env["b"](300), -498)

    def test_loop_eligibility(self):
        from unittest.mock import patch

        from benchmarks.shared_cps.compare import COLD, RECURSIVE_CAPTURE
        from ocotillo.lang import cps, python_cps

        def optimized(source, **options):
            with patch.object(python_cps, "_compile", wraps=python_cps._compile) as emit:
                compile_module(source, regions=False, **options)
            return sum(isinstance(call.args[0].body, cps.FoldLoop) for call in emit.call_args_list)

        self.assertEqual(optimized(COLD), 2)
        self.assertEqual(optimized(RECURSIVE_CAPTURE), 1)
        self.assertEqual(optimized(COLD, loops=False), 0)
        self.assertEqual(optimized(COLD, compact=False), 0)
        self.assertEqual(optimized(COLD.replace("(+ n (right", "(- n (right")), 0)
        self.assertEqual(optimized(COLD + "(define (replace x) (set! left x))"), 0)
        self.assertEqual(optimized(RECURSIVE_CAPTURE.replace(
            "(set! visits", "(set! n n) (set! visits")), 0)
        self.assertEqual(optimized(RECURSIVE_CAPTURE.replace(
            "(walk (- n 1))", "(walk (- n 1) n)")), 0)

    def test_mutual_loop_spills_into_dynamic_extent(self):
        env, _ = compile_module("""
          (define saved #f)
          (define visits 0)
          (define p (make-parameter 0))
          (define (left n acc)
            (set! visits (+ visits 1))
            (if (= n 0)
                (parameterize ((p 17))
                  (+ (p) (call/cc (lambda (k) (set! saved k) 8))))
                (- acc (right (- n 1) acc n))))
          (define (right n x y)
            (set! visits (+ visits 1))
            (if (= n 0)
                (call/cc (lambda (k) (set! saved k) 1))
                (- y (left (- n 1) (+ x 2)))))""", regions=False)
        result = Compiler(env).evaluate_source("""
          (import (srfi 64))
          (test-begin "pending return operands")
          (define runner (test-runner-current))
          (test-equal 44 (left 2 21))
          (define even-return saved)
          (test-equal 40 (left 3 21))
          (test-equal 34 (saved 7))
          (test-equal 43 (even-return 7))
          (test-equal 26 (even-return -10))
          (test-equal 7 visits)
          (test-equal 0 (p))
          (test-end "pending return operands")
          (test-runner-fail-count runner)""", "<fold-loops>", persistent=False)
        self.assertEqual(result, 0)

    def test_loop_freezes_reads_and_preserves_association(self):
        for loops in (False, True):
            env, _ = compile_module("""
              (define saved #f)
              (define state 10)
              (define (walk n)
                (if (= n 0) (call/cc (lambda (k) (set! saved k) 2))
                    (- state (walk (begin (set! state (+ state 1)) (- n 1))))))""",
                                    regions=False, loops=loops)
            # 10 - (11 - (12 - 2)). Each read precedes its corresponding store.
            self.assertEqual(env["walk"](3), 9)
            self.assertEqual(env["saved"](5), 6)
            self.assertEqual(env["saved"](10), 1)
            self.assertEqual(env["state"], 13)

    def test_loop_stops_at_closure_creation(self):
        env, _ = compile_module("""
          (define saved #f)
          (define first #f)
          (define (walk n)
            (set! first (if first first (lambda () n)))
            (if (= n 0) (call/cc (lambda (k) (set! saved k) 1))
                (+ n (walk (- n 1)))))""")
        self.assertEqual(env["walk"](3), 7)
        self.assertEqual(env["first"](), 3)
        self.assertEqual(env["saved"](10), 16)

    def test_loop_matches_compact_cps(self):
        from benchmarks.shared_cps.compare import COLD

        for op in ("+", "-", "*", "=", "<", ">", "<=", ">="):
            source = COLD.split("(define (run)")[0].replace("(+ n", f"({op} n")
            # Step by two to exercise both normal completion and a capture
            # after a variable number of iterations.
            source = source.replace("(- n 1)", "(- n 2)").replace(
                "(= n 0)", "(< n 1)")
            plain, fused = [compile_module(source, regions=False, loops=enabled)[0]
                            for enabled in (False, True)]
            # Comparisons produce booleans, so only feed numeric results
            # into a single comparison. Arithmetic can nest arbitrarily.
            stop = 67 if op in ("+", "-", "*") else 3
            for start in ("left", "right"):
                for n in range(-2, stop):
                    prior = plain["saved"], fused["saved"]
                    self.assertEqual(plain[start](n), fused[start](n))
                    self.assertEqual(plain["saved"] is prior[0], fused["saved"] is prior[1])
                    if plain["saved"] is not prior[0]:
                        for value in (-1, 0, 7):
                            self.assertEqual(plain["saved"](value), fused["saved"](value))

    def test_escaping_named_let_carries_receiver(self):
        env, routes = compile_module("""
          (define (run)
            (call/cc (lambda (k)
              (let loop ((v #f)) (if v (k v) loop)))))""")
        self.assertEqual(routes, {"run"})
        loop = env["run"]()
        self.assertEqual(loop(5), 5)
        self.assertEqual(loop(7), 7)

    def test_direct_workloads_keep_stock_bodies(self):
        from types import FunctionType

        from benchmarks.shared_cps.compare import CAPTURE, WORK, direct, persistent

        for workload in ("fib", "selftail", "sieve", "closures", "callbacks", "mapfold", "callcc"):
            source = (WORK / f"{workload}.scm").read_text()
            for extra in ("", CAPTURE):
                with self.subTest(workload=workload, mixed=bool(extra)):
                    stock, _ = direct(source + extra)
                    for build in (compile_module, persistent):
                        env, routes = build(source + extra)
                        self.assertEqual(routes, {"capture"} if extra else set())
                        checked = set()
                        for name, fn in stock.items():
                            if name in routes or not isinstance(fn, FunctionType):
                                continue
                            body = getattr(fn, "_scheme_raw", fn)
                            if body.__globals__ is stock:
                                self.assertEqual(fn.__code__, env[name].__code__, name)
                                self.assertEqual(body.__code__,
                                                 getattr(env[name], "_scheme_raw", env[name]).__code__, name)
                                checked.add(name)
                        self.assertIn("run", checked)

    def test_shared_control_uses_binding_identity(self):
        from ocotillo.lang import cps, ir

        cc = ir.GlobalRef("renamed")
        producer = ir.Lambda([], None, ir.Call(cc, [ir.GlobalRef("callback")]))
        consumer = ir.GlobalRef("call/cc")  # shadowed, ordinary variable
        values = ir.PyRef("host", ["produce"], constant=True)
        procedure = ir.Lambda([], None, ir.Call(values, [producer, consumer]))
        resolve = {cc: cps.Control.CALL_CC, values: cps.Control.CALL_WITH_VALUES}.get
        graph = cps.lower(procedure, resolve)
        first = graph.body
        self.assertIsInstance(first.value.body.continuation.body, cps.Capture)
        second = first.continuation.body
        self.assertIs(second.value, consumer)
        call = second.continuation.body
        self.assertEqual(call, cps.Transfer(first.continuation.parameter,
                                           cps.Receive(second.continuation.parameter,
                                                       graph.parameters[0]), ()))
        with self.assertRaisesRegex(NotImplementedError, "host reference"):
            cps.lower(procedure, lambda _: None)

    def test_distinct_invocations_of_same_dynamic_frame(self):
        from ocotillo.lang.cps import Extent, transition

        root = Extent.extend(None, object())
        frame = object()
        a = Extent.extend(root, frame)
        b = Extent.extend(root, frame)
        child = Extent.extend(b, frame)
        self.assertEqual(transition(a, child), (root, (child, b)))
        self.assertEqual(transition(child, a), (root, (a,)))
        self.assertEqual(transition(child, child), (child, ()))
        self.assertEqual(transition(child, None), (None, ()))
        self.assertEqual(transition(None, child), (None, (child, b, root)))

    def test_resuming_hooks_mid_transfer(self):
        env, _ = compile_module("""
          (define before #f)
          (define after #f)
          (define resume #f)
          (define log 0)
          (define (mark n) (set! log (+ (* 10 log) n)))
          (define (run)
            (call/cc (lambda (exit)
              (dynamic-wind
                (lambda ()
                  (call/cc (lambda (k) (set! before k) 0))
                  (mark 1))
                (lambda ()
                  (dynamic-wind
                    (lambda () (mark 2))
                    (lambda () (exit (call/cc (lambda (k) (set! resume k) 7))))
                    (lambda ()
                      (call/cc (lambda (k) (set! after k) 0))
                      (mark 3))))
                (lambda () (mark 4))))))""")
        result = Compiler(env).evaluate_source("""
          (import (srfi 64))
          (test-begin "captured hooks")
          (define runner (test-runner-current))
          (test-equal 7 (run))
          (test-equal 8 (resume 8))
          (test-equal 12341234 log)
          (test-equal 8 (before 0))
          (test-equal 8 (before 0))
          (test-equal 1234123412341234 log)
          (test-equal 8 (after 0))
          (test-equal 8 (after 0))
          ;; Re-entering the inner after first runs the outer before.
          (test-equal 1234123412341234134134 log)
          (test-end "captured hooks")
          (test-runner-fail-count runner)""", "<hooks>", persistent=False)
        self.assertEqual(result, 0)

    def test_compact_return_to_dynamic_scope(self):
        for compact in (False, True):
            env, _ = compile_module("""
              (define saved #f)
              (define p (make-parameter 99))
              (define (run)
                (parameterize ((p 10))
                  (+ (p) (call/cc (lambda (k) (set! saved k) 1)))))""", compact=compact)
            self.assertEqual(env["run"](), 11)
            self.assertEqual(env["saved"](5), 15)
            self.assertEqual(env["p"](), 99)

    def test_indirect_control_and_rest_arguments(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (consume first . more) (+ first (car more)))
          (define (invoke capture collect)
            (collect (lambda () (capture (lambda (k) (set! saved k) (values 2 3))))
                     consume))
          (define (run) (invoke call/cc call-with-values))""")
        self.assertEqual(env["run"](), 5)
        self.assertEqual(env["saved"](3, 4, 5), 7)

    def test_deep_wind_reuses_saved_path(self):
        from benchmarks.shared_cps.profile_cps import NESTED

        env, _ = compile_module(NESTED)
        depth = 1500
        self.assertEqual(env["walk"](depth), 1)
        for i in (2, 3):
            self.assertEqual(env["saved"](i), i)
            self.assertEqual(env["hits"], 2 * depth * i)

    def test_arity_error_unwinds_and_preserves_saved_path(self):
        env, _ = compile_module("""
          (define saved #f)
          (define p (make-parameter 1))
          (define (run)
            (parameterize ((p 10))
              (let-values (((a b) (call/cc (lambda (k) (set! saved k) (values 2 3)))))
                (+ (p) (+ a b)))))""")
        self.assertEqual(env["run"](), 15)
        with self.assertRaises(TypeError):
            env["saved"](1)
        self.assertEqual(env["p"](), 1)
        self.assertEqual(env["saved"](4, 5), 19)

    def test_error_in_before_does_not_run_after(self):
        env, _ = compile_module("""
          (define saved #f)
          (define entered #f)
          (define count 0)
          (define (run)
            (guard (x (else 99))
              (dynamic-wind
                (lambda () (if entered (error "again") (set! entered #t)))
                (lambda () (call/cc (lambda (k) (set! saved k) 1)))
                (lambda () (set! count (+ count 1))))))""")
        self.assertEqual(env["run"](), 1)
        self.assertEqual(env["saved"](2), 99)
        self.assertEqual(env["count"], 1)

    def test_sibling_winds_share_outer_extent(self):
        env, _ = compile_module("""
          (define saved #f)
          (define log 0)
          (define (mark n) (set! log (+ (* 10 log) n)))
          (define (run)
            (dynamic-wind (lambda () (mark 1))
              (lambda ()
                (let ((x (dynamic-wind (lambda () (mark 2))
                           (lambda () (call/cc (lambda (k) (set! saved k) 0)))
                           (lambda () (mark 3)))))
                  (if (= x 0)
                      (dynamic-wind (lambda () (mark 4))
                        (lambda () (saved 7)) (lambda () (mark 5)))
                      x)))
              (lambda () (mark 6))))""")
        self.assertEqual(env["run"](), 7)
        self.assertEqual(env["log"], 12345236)
        self.assertEqual(env["saved"](9), 9)
        self.assertEqual(env["log"], 123452361236)

    def test_dynamic_values(self):
        env, _ = compile_module("""
          (define saved #f)
          (define p (make-parameter 2))
          (define (run)
            (call-with-values
              (lambda ()
                (parameterize ((p 5))
                  (dynamic-wind (lambda () (p (+ (p) 1)))
                    (lambda ()
                      (call-with-values
                        (lambda () (call/cc (lambda (k) (set! saved k) (values))))
                        (lambda xs (values (p) xs))))
                    (lambda () (values 1 2)))))
              (lambda (n xs) (list n xs (p)))))""")
        result = Compiler(env).evaluate_source("""
          (import (srfi 64))
          (test-begin "dynamic returns")
          (define runner (test-runner-current))
          (test-equal '(6 () 2) (run))
          (test-equal '(7 (3 4) 2) (saved 3 4))
          (test-equal '(8 (1) 2) (saved 1))
          (test-equal '(9 () 2) (saved))
          (test-end "dynamic returns")
          (test-runner-fail-count runner)""", "<dynamic-checks>", persistent=False)
        self.assertEqual(result, 0)

    def test_nested_handlers_and_guard(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (run)
            (with-exception-handler (lambda (x) (+ x 10))
              (lambda ()
                (guard (x (#f 0))
                  (with-exception-handler (lambda (x) (raise-continuable (+ x 1)))
                    (lambda ()
                      (raise-continuable
                        (call/cc (lambda (k) (set! saved k) 1)))))))))""")
        self.assertEqual(env["run"](), 12)
        self.assertEqual(env["saved"](4), 15)

    def test_after_raises_and_restores(self):
        env, _ = compile_module("""
          (define saved #f)
          (define p (make-parameter 9))
          (define (run)
            (guard (x (else (+ (p) x)))
              (parameterize ((p 1))
                (dynamic-wind (lambda () 0)
                  (lambda () (call/cc (lambda (k) (set! saved k) 1)))
                  (lambda () (raise (p)))))))""")
        self.assertEqual(env["run"](), 10)
        self.assertEqual(env["saved"](2), 10)
        self.assertEqual(env["p"](), 9)

    def test_multi_shot_after_return(self):
        source = """
          (define saved #f)
          (define (capture)
            (let ((x 0))
              (let ((n (call/cc (lambda (k) (set! saved k) 1))))
                (set! x (+ x n)) x)))
          (define (run) (+ 10 (capture)))"""
        env, routes = compile_module(source)
        self.assertEqual(routes, {"capture", "run"})
        self.assertEqual(env["run"](), 11)
        resume = env["saved"]
        self.assertEqual(resume(2), 13)
        self.assertEqual(resume(3), 16)
        stock = Compiler()
        stock.bootstrap()
        stock.run(source, persistent=False)
        self.assertEqual(stock.env["run"](), 11)
        with self.assertRaises(ContinuationError):
            stock.env["saved"](2)

    def test_reentry_without_replaying_operands(self):
        env, _ = compile_module("""
          (define count 0)
          (define saved #f)
          (define (run)
            (+ (begin (set! count (+ count 1)) count)
               (call-with-current-continuation (lambda (k) (set! saved k) 2))))""")
        self.assertEqual(env["run"](), 3)
        self.assertEqual(env["saved"](40), 41)
        self.assertEqual(env["count"], 1)

    def test_abandon_current_context(self):
        env, _ = compile_module("""
          (define (run)
            (let ((saved #f))
              (let ((n (call/cc (lambda (k) (set! saved k) 0))))
                (if (< n 10000) (+ 100 (saved (+ n 1))) n))))""")
        self.assertEqual(env["run"](), 10000)

    def test_recursive_tail_transfer(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (run)
            (let loop ((i 10000))
              (if (= i 0) (call/cc (lambda (k) (set! saved k) 1))
                  (loop (- i 1)))))""")
        self.assertEqual(env["run"](), 1)
        self.assertEqual(env["saved"](5), 5)

    def test_escape_and_unrelated_code_stay_direct(self):
        source = """
          (define (hot x) (+ x 1))
          (define (search xs)
            (call/cc (lambda (exit)
              (for-each (lambda (x) (if (= x 42) (exit x) #f)) xs) #f)))
          (define (run) (search '(3 42 9)))
          (define (other) (call/cc (lambda (k) (lambda (x) (k x)))))"""
        env, routes = compile_module(source)
        self.assertEqual(routes, {"other"})
        self.assertEqual(env["run"](), 42)
        self.assertEqual(env["other"]()(5), 5)
        stock = Compiler()
        stock.bootstrap()
        stock.run(source, persistent=False)
        for name in ("hot", "search", "run"):
            self.assertEqual(env[name].__code__.co_code, stock.env[name].__code__.co_code)

    def test_capture_through_higher_order_parameter(self):
        env, routes = compile_module("""
          (define saved #f)
          (define (invoke f) (+ 3 (f)))
          (define (run)
            (invoke (lambda () (call/cc (lambda (k) (set! saved k) 1)))))""")
        self.assertEqual(routes, {"invoke", "run"})
        self.assertEqual(env["run"](), 4)
        self.assertEqual(env["saved"](39), 42)

    def test_srfi_64_saved_location(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (capture)
            (let ((x 0))
              (let ((n (call/cc (lambda (k) (set! saved k) 1))))
                (set! x (+ x n))
                x)))""")
        check = Compiler(env)
        result = check.evaluate_source("""
          (import (srfi 64))
          (test-begin "shared CPS")
          (define runner (test-runner-current))
          (test-equal "first return" 1 (capture))
          (test-equal "first re-entry" 3 (saved 2))
          (test-equal "second re-entry" 6 (saved 3))
          (test-end "shared CPS")
          (test-runner-fail-count runner)""", "<cps-checks>", persistent=False)
        self.assertEqual(result, 0)

    def test_guarded_cycle_and_actual_capture(self):
        from benchmarks.shared_cps.compare import COLD

        for regions in (True, False):
            env, routes = compile_module(COLD, regions=regions)
            self.assertEqual(routes, {"left", "right", "run"})
            self.assertEqual(env["left"].direct is not None, regions)
            self.assertEqual(env["run"].direct is not None, regions)
            self.assertEqual(env["run"](), 39000)
            self.assertIs(env["saved"], False)
            self.assertEqual(env["right"](-2), -1)
            resume = env["saved"]
            self.assertEqual(resume(20), 18)
            self.assertEqual(resume(21), 19)
            self.assertEqual(env["left"](4), 10)

    def test_recursive_guard_must_hold_at_every_call(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (first n) (second (- n 2)))
          (define (second n)
            (if (< n 0) (call/cc (lambda (k) (set! saved k) 7))
                (first n)))
          (define (run) (+ 10 (second 3)))""")
        for key in ("first", "second", "run"):
            self.assertIsNone(env[key].direct)
        self.assertEqual(env["run"](), 17)
        self.assertEqual(env["saved"](32), 42)

    def test_no_replay_before_capture(self):
        env, _ = compile_module("""
          (define saved #f)
          (define visits 0)
          (define (walk n)
            (set! visits (+ visits 1))
            (if (< n 0)
                (call/cc (lambda (k) (set! saved k) 0))
                (+ 1 (walk (- n 1)))))""")
        self.assertIsNone(env["walk"].direct)
        self.assertEqual(env["walk"](3), 4)
        self.assertEqual(env["visits"], 5)
        self.assertEqual(env["saved"](38), 42)
        self.assertEqual(env["visits"], 5)

    def test_mutable_read_stays_before_capture(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (run)
            (let ((x 10))
              (+ x (call/cc (lambda (k) (set! x 99) (set! saved k) 1)))))""")
        self.assertEqual(env["run"](), 11)
        self.assertEqual(env["saved"](32), 42)

    def test_unproven_loop_argument_never_uses_direct_copy(self):
        env, _ = compile_module("""
          (define saved #f)
          (define (worker n)
            (if (< n 0) (call/cc (lambda (k) (set! saved k) 7)) n))
          (define (run)
            (let loop ((n 1))
              (if (< n 0) (+ 2 (worker n)) (loop (- n 1)))))""")
        self.assertIsNone(env["run"].direct)
        self.assertEqual(env["run"](), 9)
        self.assertEqual(env["saved"](40), 42)

    def test_guarded_stack_limit(self):
        import sys
        from benchmarks.shared_cps.compare import COLD

        env, _ = compile_module(COLD)
        limit = sys.getrecursionlimit()
        try:
            sys.setrecursionlimit(500)
            self.assertEqual(env["left"](5000), 12502500)
        finally:
            sys.setrecursionlimit(limit)
        self.assertIs(env["saved"], False)

    def test_guard_decisions_match_forced_cps(self):
        from benchmarks.shared_cps.compare import COLD
        from itertools import product

        definitions = COLD.split("(define (run)")[0]
        for step, cutoff, base in product((1, 2, 3), (-2, 0, 2), (0, 1, 3)):
            source = (definitions.replace("(< n 0)", f"(< n {cutoff})")
                      .replace("(= n 0)", f"(= n {base})")
                      .replace("(- n 1)", f"(- n {step})"))
            guarded, _ = compile_module(source)
            forced, _ = compile_module(source, regions=False)
            for fn, n in product(("left", "right"), range(-3, 26)):
                previous = guarded["saved"], forced["saved"]
                self.assertEqual(guarded[fn](n), forced[fn](n))
                captured = guarded["saved"] is not previous[0]
                self.assertEqual(captured, forced["saved"] is not previous[1])
                if captured:
                    for value in (14, -3):
                        self.assertEqual(guarded["saved"](value), forced["saved"](value))

    def test_deep_persistent_chain_reentry(self):
        from benchmarks.shared_cps.compare import RECURSIVE_CAPTURE

        for compact in (False, True):
            env, _ = compile_module(RECURSIVE_CAPTURE, compact=compact)
            for depth in (0, 1, 23, 24, 25, 50, 5000):
                expected = depth * (depth + 1) // 2
                before = env["visits"]
                self.assertEqual(env["walk"](depth), expected + 1)
                resume = env["saved"]
                self.assertEqual(resume(5), expected + 5)
                self.assertEqual(resume(-3), expected - 3)
                self.assertEqual(env["visits"] - before, depth + 1)

    def test_compact_frames_preserve_order_and_join(self):
        for op, first, second in (("-", 7, 5), ("*", 30, 50), ("<", False, False),
                                   (">=", True, True), ("=", False, False)):
            env, _ = compile_module(f"""
              (define saved #f)
              (define (capture) (call/cc (lambda (k) (set! saved k) 3)))
              (define (run)
                (let ((result ({op} 10 (capture))))
                  (if result result #f)))""")
            self.assertEqual(env["run"](), first)
            self.assertEqual(env["saved"](5), second)
            self.assertEqual(env["saved"](3), first)

    def test_compact_entry_preserves_arity(self):
        env, _ = compile_module("""
          (define (run x) (call/cc (lambda (k) (if x k #f))))""")
        with self.assertRaises(TypeError):
            env["run"](False, 1)
