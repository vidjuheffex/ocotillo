"""Single-list callback specialization in emitted and cached Python."""

import unittest
from fractions import Fraction

from ocotillo.lang.module import Compiler
from ocotillo.runtime.pairs import Pair, scheme_list


class HigherOrderTests(unittest.TestCase):
    def compile(self, source, *, debug=False):
        compiler = Compiler(source_locations=debug)
        python = compiler.run("(import (scheme base) (only (srfi 1) fold))\n" + source)
        return compiler.env, python

    def test_live_iterators_in_cached_python(self):
        _, python = self.compile("""
            (import (rename (only (scheme list) map) (map transform)))
            (define (scale xs k) (transform (lambda (x) (* k x)) xs))
            (define (visit xs f) (for-each (lambda (x) (f x)) xs))
            (define (reduce xs) (fold (lambda (x s) (- x s)) 10 xs))
        """)
        self.assertEqual(python.count("while "), 3)
        env = {"__name__": "replayed_callbacks"}
        exec(python, env)
        xs = scheme_list(1, 2)
        self.assertEqual(env["scale"](xs, 4), scheme_list(4, 8))
        self.assertEqual(env["scale"]((), 4), ())
        self.assertEqual(env["reduce"](xs), 11)
        seen = []
        self.assertIsNone(env["visit"](xs, seen.append))
        self.assertEqual(seen, [1, 2])

        env["transform"] = lambda step, items: step
        env["for__each"] = lambda step, items: step(9)
        env["fold"] = lambda step, seed, items: step(3, seed)
        saved = env["scale"](xs, 4)
        self.assertEqual(saved(7), 28)
        self.assertEqual(env["visit"](xs, lambda x: x + 1), 10)
        self.assertEqual(env["reduce"](xs), -7)

    def test_operand_order_and_reentry(self):
        env, _ = self.compile("""
            (define (go get) (fold (lambda (x s) (+ x s)) (get 1) (get 2)))
            (define (applyall f xs) (map (lambda (x) (f x)) xs))
        """)
        seen = []

        def get(i):
            seen.append(i)
            env["fold"] = lambda step, seed, items: seed
            return 1 if i == 1 else scheme_list(2, 3)

        self.assertEqual(env["go"](get), 6)
        self.assertEqual(seen, [1, 2])
        self.assertEqual(env["go"](get), 1)
        self.assertEqual(seen, [1, 2, 1, 2])
        applyall = env["applyall"]
        xs = scheme_list(1, 2)
        result = applyall(lambda k: applyall(lambda x: k * x, xs), xs)
        self.assertEqual(result, scheme_list(xs, scheme_list(2, 4)))

    def test_exception_stops_traversal(self):
        env, _ = self.compile("""
            (define (visit xs f) (for-each (lambda (x) (f x)) xs))
        """)
        seen = []

        def visit(x):
            seen.append(x)
            if x == 2:
                raise ValueError("stop")

        with self.assertRaisesRegex(ValueError, "stop"):
            env["visit"](scheme_list(1, 2, 3), visit)
        self.assertEqual(seen, [1, 2])

    def test_captured_callback_tail_chain(self):
        env, python = self.compile("""
            (define (compose f g) (lambda (x) (f (g x))))
            (define (down n) (if (= n 0) n (next (- n 1))))
            (define next (compose down (lambda (x) x)))
        """)
        self.assertIn("callback_target", python)
        self.assertEqual(env["next"](50000), 0)
        double = env["compose"](lambda x: x * 2, lambda x: x + 1)
        self.assertEqual(double(4), 10)

    def test_forwarding_keeps_live_parameters_and_argument_order(self):
        env, python = self.compile("""
            (define (mutable f)
              (let ((call (lambda (x) (f x))))
                (set! f (lambda (x) (* 3 x)))
                call))
        """)
        self.assertNotIn("callback_target", python)
        self.assertEqual(env["mutable"](lambda x: x)(7), 21)
        _, python = self.compile("""
            (define (flip f) (lambda (x y) (f y x)))
        """)
        self.assertIn("callback_target", python)
        env = {"__name__": "replayed_forwarder"}
        exec(python, env)
        self.assertEqual(env["flip"](lambda a, b: a - b)(1, 5), 4)

    def test_fold_plus_dispatch(self):
        env, _ = self.compile("(define (sum xs) (fold + 0 xs))")
        total = env["sum"]
        self.assertEqual(total(scheme_list(2**100, 1)), 2**100 + 1)
        self.assertIs(type(total(scheme_list(1, Fraction(1, 2), Fraction(1, 2)))), int)

        class Element:
            def __add__(self, acc):
                return acc + 10

        with self.assertRaisesRegex(TypeError, "expected a number"):
            total(scheme_list(1, Element(), 2))
        env["_Zplus_"] = lambda item, acc: item + acc
        self.assertEqual(total(scheme_list(1, Element(), 2)), 13)
        env["_Zplus_"] = lambda item, acc: item - acc
        self.assertEqual(total(scheme_list(3, 4)), 1)

    def test_generic_calls(self):
        env, python = self.compile("""
            (define (many xs) (map (lambda (x y) (+ x y)) xs xs))
            (define (rest xs) (map (lambda args args) xs))
            (define (wrong xs) (map (lambda (a b) a) xs))
            (define (shadow map xs) (map (lambda (x) (* x x)) xs))
            (define (local fold xs) (fold (lambda (x a) (+ x a)) 0 xs))
            (define (escape xs) (map (lambda (x) (lambda () x)) xs))
        """)
        self.assertNotIn("while ", python)
        xs = Pair(4, ())
        self.assertEqual(env["shadow"](lambda f, xs: f(xs.car), xs), 16)
        self.assertEqual(env["local"](lambda f, s, xs: 99, xs), 99)
        with self.assertRaises(TypeError):
            env["wrong"](xs)
        _, python = self.compile("(define (f xs) (map (lambda (x) (* x x)) xs))", debug=True)
        self.assertNotIn("while ", python)
