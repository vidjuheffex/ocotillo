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

    def test_shared_checks_in_cached_code(self):
        source = """
            (define (tree p) (if (pair? p) (+ (car p) (cdr p)) 'leaf))
            (define (items p) (if (null? p) 'empty (+ (car p) (cdr p))))
        """
        _, python = self.compile(source)
        self.assertEqual(python.count("_Z_builtins_type(p)"), 2)
        env = {"__name__": "replayed_checks"}
        exec(python, env)
        p = Pair(1, 2)
        self.assertEqual(env["tree"](p), 3)
        self.assertEqual(env["items"](p), 3)
        self.assertEqual(str(env["tree"](0)), "leaf")
        self.assertEqual(str(env["items"](())), "empty")

        # Zero is true in Scheme. Replacing either predicate must still
        # leave the exact type guard defined on entry to the selectors.
        env["pair_Zq_"] = lambda x: 0
        env["null_Zq_"] = lambda x: False
        for name in ("tree", "items"):
            self.assertEqual(env[name](p), 3)
            with self.assertRaisesRegex(TypeError, "car expected a pair"):
                env[name](0)

        def change_tail(value):
            env["cdr"] = lambda x: 40
            return value.car

        env["car"] = change_tail
        self.assertEqual(env["items"](p), 41)
        _, debug = self.compile(source, debug=True)
        self.assertNotIn("_Z_pairs_Pair", debug)

    def test_shared_checks_preserve_host_behavior(self):
        class Derived(Pair):
            def __eq__(self, other):
                return 0

        class Foreign:
            car = 1
            cdr = 2

        env, python = self.compile("""
            (define (read p)
              (if (null? p) 'empty (if (pair? p) (+ (car p) (cdr p)) 'atom)))
            (define (firsts p) (if (null? p) #f (+ (caar p) (cadr p))))
        """)
        self.assertEqual(python.count("_Z_builtins_type(p)"), 2)
        self.assertEqual(str(env["read"](Derived(1, 2))), "empty")
        self.assertEqual(str(env["read"](Foreign())), "atom")
        self.assertEqual(env["firsts"](Pair(Pair(1, 2), Pair(3, 4))), 4)
        with self.assertRaisesRegex(TypeError, "car expected a pair, got 3"):
            env["firsts"](Pair(Pair(1, 2), 3))

    def test_guard_scope_and_single_access(self):
        env, python = self.compile("""
            (define (discard p) (if (pair? p) 1 2) 3)
            (define (single p) (if (null? p) #f (cdr p)))
            (define (later p) (if (pair? p) (lambda () (+ (car p) (cdr p))) #f))
            (define (switch p x)
              (if (pair? p)
                  (let ((a (car p))) (set! p x) (+ a (cdr p)))
                  #f))
        """)
        self.assertNotIn("is_pair =", python)
        p = Pair(1, 2)
        later = env["later"](p)
        p.car = 4
        self.assertEqual(later(), 6)
        with self.assertRaisesRegex(TypeError, "cdr expected a pair"):
            env["switch"](p, False)
        seen = []
        env["pair_Zq_"] = seen.append
        self.assertEqual(env["discard"](p), 3)
        self.assertEqual(seen, [p])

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
