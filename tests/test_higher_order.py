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

    def test_composition_guard_and_replay(self):
        source = """
            (define (chain first second third)
              (lambda (x) (second (third (first x)))))
            (define (make)
              (let ((f (chain (lambda (n) (+ n 1))
                              (lambda (n) (- n 3))
                              (lambda (n) (* n n)))))
                f))
        """
        env, python = self.compile(source)
        self.assertIn("is _Z_factory_", python)
        self.assertIn("x = x * x", python)
        replay = {"__name__": "replayed_chain"}
        exec(python, replay)

        class Foreign(int):
            def __add__(self, other):
                raise AssertionError("foreign addition")

        for ns in (env, replay):
            f = ns["make"]()
            self.assertIsNot(f, ns["make"]())
            with self.assertRaises(TypeError):
                f(x=1)
            self.assertEqual(f(2**80), (2**80 + 1)**2 - 3)
            self.assertEqual(f(Fraction(1, 2)), Fraction(-3, 4))
            self.assertEqual(f(1j), -3+2j)
            self.assertIs(type(f(2.0)), float)
            for x in (False, "2", Foreign(2)):
                with self.assertRaisesRegex(TypeError, "expected a number"):
                    f(x)
            original = ns["chain"]
            seen = []

            def replacement(*args):
                seen.append(args)
                return lambda x: [fn(x) for fn in args]

            ns["chain"] = replacement
            self.assertEqual(ns["make"]()(4), [5, 1, 16])
            self.assertEqual(len(seen), 1)
            self.assertEqual(f(4), 22)
            ns["chain"] = original
            self.assertEqual(ns["make"]()(4), 22)

        _, debug = self.compile(source, debug=True)
        self.assertNotIn("_Z_factory_", debug)

    def test_composition_keeps_intermediate_checks(self):
        env, _ = self.compile("""
            (define (pipe f g) (lambda (a) (g (f a))))
            (define (ignored x)
              (let ((fn (pipe (lambda (z) (* z 2)) (lambda (z) 4)))) (fn x)))
            (define (identity x)
              (let ((fn (pipe (lambda (z) z) (lambda (z) z)))) (fn x)))
        """)
        self.assertEqual(env["ignored"](8), 4)
        with self.assertRaisesRegex(TypeError, "expected a number"):
            env["ignored"](False)
        obj = object()
        self.assertIs(env["identity"](obj), obj)

    def test_composition_retains_dynamic_callbacks(self):
        env, python = self.compile("""
            (define (pipe f g) (lambda (x) (g (f x))))
            (define (live start)
              (let ((fn (pipe (lambda (n) (+ n start)) (lambda (n) (* n n)))))
                (set! start 3) (fn 2)))
            (define (repeated f g) (lambda (x) (g (f (f x)))))
            (define (again n)
              (let ((fn (repeated (lambda (x) (+ x 1)) (lambda (x) (- x)))))
                (fn n)))
            (define (invalid n)
              (let ((fn (pipe (lambda (x y) (+ x y)) (lambda (x) (* x x)))))
                (fn n)))
        """)
        self.assertNotIn("is _Z_factory_", python)
        self.assertEqual(env["live"](10), 25)
        self.assertEqual(env["again"](4), -6)
        with self.assertRaises(TypeError):
            env["invalid"](3)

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

    def test_private_map_numeric_guards_and_replay(self):
        _, python = self.compile("""
            (define (squares xs)
              (let ((s 0) (ys (map (lambda (x) (* x x)) xs)))
                (for-each (lambda (y) (set! s (+ s y))) ys) s))
            (define (identitysum xs)
              (let ((s 0) (ys (map (lambda (x) x) xs)))
                (for-each (lambda (y) (set! s (+ s y))) ys) s))
        """)
        self.assertIn("if _Z_integers:", python)
        self.assertIn("s = s + _Z_item\n", python)
        env = {"__name__": "replay"}
        exec(python, env)
        squares = env["squares"]
        self.assertEqual(squares(()), 0)
        self.assertEqual(squares(scheme_list(1, 2, 3)), 14)
        self.assertEqual(squares(scheme_list(3, Fraction(1, 2), 1)), Fraction(41, 4))
        self.assertIs(type(squares(scheme_list(1, 2.0))), float)

        class Foreign(int):
            def __radd__(self, other):
                raise AssertionError("unchecked addition")

        for bad in (True, "a", Foreign(1)):
            for fn in (squares, env["identitysum"]):
                with self.assertRaisesRegex(TypeError, "expected a number"):
                    fn(scheme_list(1, bad, 3))

        # Only the normal producer's result has a private representation.
        env["map"] = lambda f, xs: scheme_list(9, 1)
        self.assertEqual(squares(()), 10)
        marker = object()
        env["map"] = lambda f, xs: marker
        seen = []
        env["for__each"] = lambda f, xs: seen.append(xs)
        self.assertEqual(squares(()), 0)
        self.assertIs(seen[0], marker)

    def test_private_map_order_and_late_replacement(self):
        env, python = self.compile("""
            (define (visit f g xs)
              (let ((ys (map (lambda (x) (f x)) xs)))
                (for-each (lambda (x) (g x)) ys) 42))
            (define (escape xs)
              (let ((ys (map (lambda (x) x) xs)))
                (for-each (lambda (x) #t) ys) ys))
            (define (noop xs)
              (let ((ys (map (lambda (x) x) xs)))
                (for-each (lambda (x) #f) ys) 1))
        """)
        self.assertIn("py_to_list", python)
        xs = scheme_list(1, 2)
        self.assertEqual(env["noop"](xs), 1)
        self.assertIs(type(env["escape"](xs)), Pair)
        seen = []
        self.assertEqual(env["visit"](lambda x: seen.append(x) or -x, seen.append, xs), 42)
        self.assertEqual(seen, [1, 2, -1, -2])
        seen.clear()
        with self.assertRaises(ZeroDivisionError):
            env["visit"](lambda x: 1 / (2 - x), seen.append, xs)
        self.assertEqual(seen, [])

        def replacement(fn, values):
            self.assertIs(type(values), Pair)
            values.car = 99
            fn(values.car)
            fn(values.cdr.car)

        def change(x):
            env["for__each"] = replacement
            return x * 2

        self.assertEqual(env["visit"](change, seen.append, xs), 42)
        self.assertEqual(seen, [99, 4])
        self.assertEqual(xs.car, 1)

    def test_local_numeric_cell_identity_and_escape(self):
        source = """
            (define (make step)
              (let ((s 1)) (lambda () (set! s (- step s)) s)))
            (define (use x)
              (let ((f (make 5))) (f) (+ x (f) (f))))
            (define (escape) (let ((f (make 5))) f))
            (define (dynamic n) (let ((f (make n))) (f)))
        """
        env, python = self.compile(source)
        self.assertIn("if make is _Z_factory_", python)
        replay = {"__name__": "replay"}
        exec(python, replay)
        for namespace in (env, replay):
            self.assertEqual(namespace["use"](10), 15)
            self.assertEqual(namespace["use"](Fraction(1, 2)), Fraction(11, 2))
            f, g = namespace["escape"](), namespace["escape"]()
            self.assertEqual([f(), f(), g()], [4, 1, 4])
            with self.assertRaisesRegex(TypeError, "expected a number"):
                namespace["dynamic"](True)
            calls = []

            def factory(n):
                calls.append(n)
                return lambda: calls.append(None) or len(calls)

            namespace["make"] = factory
            self.assertEqual(namespace["use"](10), 17)
            self.assertEqual(calls, [5, None, None, None])

        _, debug = self.compile(source, debug=True)
        self.assertNotIn("_Z_factory_", debug)

    def test_loop_guard_rechecks_after_rebinding(self):
        compiler = Compiler()
        compiler.bootstrap()
        compiler.run("""
            (define (build step)
              (let ((s 0)) (lambda () (set! s (+ s step)) s)))
            (define (run)
              (let loop ((i 1) (n 0))
                (if (= i 4) n
                    (let ((f (build i))) (f) (loop (+ i 1) (+ n (f)))))))
        """)
        run = compiler.env["run"]
        self.assertEqual(run(), 12)
        compiler.run("""
            (define (build step)
              (let ((s 1)) (lambda () (set! s (* s step)) s)))
        """)
        self.assertEqual(run(), 14)
        build = compiler.env["build"]

        def first(n):
            compiler.env["build"] = build
            return lambda: Fraction(1, 2)

        compiler.env["build"] = first
        self.assertEqual(run(), Fraction(27, 2))
        compiler.env["build"] = lambda n: lambda: True
        with self.assertRaisesRegex(TypeError, "expected a number"):
            run()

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
