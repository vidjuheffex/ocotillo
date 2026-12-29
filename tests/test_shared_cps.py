"""Semantic and routing checks for the private shared control pass."""

import unittest

from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import compile_module
from ocotillo.runtime.control_runtime import ContinuationError


class SharedControl(unittest.TestCase):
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
