"""Guarded pair primitives in emitted and cached Python."""

import unittest

from ocotillo.lang.module import Compiler
from ocotillo.runtime.pairs import Pair


class PairFastPathTests(unittest.TestCase):
    def compile(self, source, *, debug=False):
        compiler = Compiler(source_locations=debug)
        python = compiler.run("(import (scheme base))\n" + source)
        return compiler.env, python

    def test_cached_selectors_and_live_bindings(self):
        _, python = self.compile("""
            (import (rename (only (scheme list) car) (car first-item)))
            (define (head x) (first-item x))
            (define (tail x) (cdr x))
            (define (second x) (cadr x))
            (define (build x y) (cons x y))
            (define (check x) (pair? x))
            (define (empty x) (null? x))
        """)
        self.assertIn("x.car", python)
        self.assertIn("x.cdr", python)
        self.assertIn("_Z_pairs_Pair", python)
        self.assertIn("_Z_builtins_isinstance", python)
        self.assertIn("_Z_pairs_null_q", python)
        env = {"__name__": "replayed_pairs"}
        exec(python, env)
        p = env["build"](1, Pair(2, ()))
        self.assertEqual(env["second"](p), 2)
        for binding, procedure in (("first__item", "head"), ("cdr", "tail"),
                                   ("cadr", "second"), ("pair_Zq_", "check"),
                                   ("null_Zq_", "empty")):
            with self.subTest(binding=binding):
                env[binding] = lambda value: "changed"
                self.assertEqual(env[procedure](p), "changed")
        env["cons"] = lambda x, y: (y, x)
        self.assertEqual(env["build"](1, 2), (2, 1))

    def test_constructor_and_selector_evaluation_order(self):
        env, _ = self.compile("""
            (define (build f) (cons (f 1) (f 2)))
            (define (get f) (if f (cadr (f)) 'skipped))
        """)
        seen = []

        def replace(i):
            seen.append(i)
            env["cons"] = lambda a, b: (b, a)
            return i

        self.assertEqual(env["build"](replace), Pair(1, 2))
        self.assertEqual(env["build"](replace), (2, 1))
        self.assertEqual(seen, [1, 2, 1, 2])
        self.assertEqual(str(env["get"](False)), "skipped")

        def nested():
            seen.append(3)
            self.assertEqual(env["get"](lambda: Pair(0, Pair(4, ()))), 4)
            return Pair(1, 2)

        with self.assertRaisesRegex(TypeError, "car expected a pair, got 2"):
            env["get"](nested)
        self.assertEqual(seen, [1, 2, 1, 2, 3])
        with self.assertRaisesRegex(TypeError, "cdr expected a pair"):
            env["get"](lambda: ())

    def test_python_receivers(self):
        class Derived(Pair):
            pass

        class Foreign:
            car = 1
            cdr = 2

            def __eq__(self, other):
                return "empty" if other == () else False

        env, _ = self.compile("""
            (define (head p) (car p))
            (define (check p) (pair? p))
            (define (empty p) (null? p))
        """)
        self.assertTrue(env["check"](Derived(1, 2)))
        self.assertEqual(env["head"](Derived(1, 2)), 1)
        self.assertFalse(env["check"](Foreign()))
        self.assertEqual(env["empty"](Foreign()), "empty")
        with self.assertRaisesRegex(TypeError, "car expected a pair"):
            env["head"](Foreign())

    def test_distinct_bindings_arity_and_debugging(self):
        env, python = self.compile("""
            (import (prefix (only (srfi 101) cons car) random-))
            (define (other x) (random-car (random-cons x '())))
            (define (local car x) (car x))
            (define (wrong x) (car x x))
        """)
        self.assertNotIn("_Z_pairs_Pair", python)
        self.assertEqual(env["other"](5), 5)
        self.assertEqual(env["local"](lambda x: x, 7), 7)
        with self.assertRaises(TypeError):
            env["wrong"](Pair(1, 2))
        env, python = self.compile("(define (head x) (car x))", debug=True)
        self.assertNotIn("x.car", python)
        self.assertEqual(env["head"](Pair(1, 2)), 1)
