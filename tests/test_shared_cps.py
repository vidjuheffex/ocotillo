"""Semantic and routing checks for the private shared control pass."""

import unittest

from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import compile_module
from ocotillo.runtime.control_runtime import ContinuationError


class SharedControl(unittest.TestCase):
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
          (test-runner-fail-count runner)""", "<dynamic-checks>")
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
        stock.run(source)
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
        stock.run(source)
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
          (test-runner-fail-count runner)""", "<cps-checks>")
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
