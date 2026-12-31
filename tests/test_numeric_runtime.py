"""Semantics of native numeric paths and their Python interop fallbacks."""

import math
import sys
import unittest
from fractions import Fraction

from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import compile_module
from ocotillo.runtime.arithmetic import div
from ocotillo.runtime.base_runtime import equal_q, eqv_q, number_q
from ocotillo.runtime.hashing import equal_hash
from ocotillo.runtime.numeric_syntax import exact, Rational


class NumericRuntimeTests(unittest.TestCase):
    def test_foreign_protocols_are_not_scheme_operations(self):
        class Host:
            def unexpected(self, *args):
                raise AssertionError("implicit Python dispatch")

            __add__ = __radd__ = __eq__ = __lt__ = __hash__ = unexpected

        x, y = Host(), Host()
        self.assertFalse(number_q(x))
        self.assertFalse(eqv_q(x, y))
        self.assertFalse(equal_q([x], [y]))
        self.assertTrue(equal_q([x], [x]))
        self.assertEqual(equal_hash([x]), equal_hash([x]))
        compiler = Compiler()
        compiler.bootstrap()
        for op in ("+", "=", "<"):
            for name, expr in (("binary", f"({op} x 1)"), ("reverse", f"({op} 1 x)"),
                               ("higher", f"(apply {op} (list x 1))")):
                with self.subTest(op=op, expr=expr):
                    compiler._run_direct(f"(define ({name} x) {expr})")
                    with self.assertRaises(TypeError):
                        compiler.env[name](x)
                    env, selected = compile_module(f"""
                        (define (run x) (let ((start call/cc)) (start (lambda (k) {expr}))))""")
                    self.assertIn("run", selected)
                    with self.assertRaises(TypeError):
                        env["run"](x)

    def test_guard_proofs_do_not_cross_mutation_or_unknown_back_edges(self):
        compiler = Compiler()
        compiler.bootstrap()
        compiler.run("""
            (define (replace x) (+ x (begin (set! x #f) x)))
            (define (step x)
              (let loop ((i 0) (a 1) (b 2))
                (if (= i 2) (+ a 1) (loop (+ i 1) b x))))
            (define (sum n i acc)
              (if (= i n) acc (sum n (+ i 1) (+ acc i))))
            (define (mixed x) (+ (< x 2) 1))
        """)
        for name, args in (("replace", (1,)), ("step", (False,)), ("mixed", (3,)),
                           ("sum", (3, 0, False))):
            with self.subTest(name=name), self.assertRaises(TypeError):
                compiler.env[name](*args)
        self.assertIs(compiler.env["sum"](0, 0, False), False)
        self.assertEqual(compiler.env["sum"](10, 0, 0), 45)
        self.assertEqual(compiler.env["sum"](10, 0, 0.5), 45.5)

    def test_guarded_float_tree(self):
        class ForeignFloat(float):
            def __mul__(self, other):
                raise AssertionError("implicit Python multiplication")

        for persistent in (False, True):
            compiler = Compiler()
            compiler.bootstrap()
            run = compiler.run if persistent else compiler._run_direct
            run("""
                (define (blend a b u) (+ a (* (- b a) u)))
                (define (square-plus x y)
                  (let loop ((n 2) (z y))
                    (if (= n 0) z (loop (- n 1) (+ (* x x) z)))))
                (define (inside? x y)
                  (let loop ((n 2))
                    (if (= n 0) #t
                        (if (< (+ (* x x) (* y y)) 4.0) (loop (- n 1)) #f))))
            """)
            blend = compiler.env["blend"]
            square = compiler.env["square__plus"]
            inside = compiler.env["inside_Zq_"]
            self.assertEqual(blend(1, Fraction(3, 2), 0.5), 1.25)
            self.assertTrue(math.isnan(blend(math.inf, math.inf, 0.5)))
            # Computing the subtraction separately rounds away the unit.
            self.assertEqual(blend(1e20, 1.0, 1.0), 0.0)
            self.assertTrue(inside(1, 0.5))
            self.assertFalse(inside(0.0, math.nan))
            self.assertEqual(square(Fraction(1, 2), 1), Fraction(3, 2))
            for value in (True, ForeignFloat(1.5)):
                with self.assertRaises(TypeError):
                    square(value, 1)
                with self.assertRaises(TypeError):
                    blend(1.0, 2.0, value)
            # A checked fallback would call this binding for either product.
            def unexpected(*args):
                raise AssertionError("built-in float reached the checked fallback")

            compiler.env["_Z_arithmetic_mul"] = unexpected
            self.assertEqual(blend(1.0, 2.0, 0.25), 1.25)
            self.assertEqual(square(1.5, 2), 6.5)
            self.assertFalse(inside(2.0, 1.0))

    def test_integral_and_fractional_floats(self):
        for value in (
            0.0, -0.0, -257.0, 2.0**53, 2.0**100, sys.float_info.max,
            3.125, -0.1, 5e-324,
        ):
            with self.subTest(value=value):
                result = exact(value)
                expected = Fraction(value)
                self.assertEqual(result, expected)
                self.assertIs(type(result), int if expected.denominator == 1 else Rational)

    def test_float_subclasses_require_explicit_conversion(self):
        class ForeignFloat(float):
            def is_integer(self):
                raise AssertionError("must not use subclass integer predicate")

            def as_integer_ratio(self):
                return (7, 2)

            def __truediv__(self, other):
                return ("division", other)

            def __rtruediv__(self, other):
                return ("reflected division", other)

        value = ForeignFloat(4.0)
        with self.assertRaises(TypeError):
            exact(value)
        with self.assertRaises(TypeError):
            div(value, 2.0)
        with self.assertRaises(TypeError):
            div(2.0, value)
        self.assertEqual(exact(float(value)), 4)
        self.assertEqual(value / 2.0, ("division", 2.0))

    def test_mixed_native_and_foreign_integer(self):
        class ForeignInt(int):
            def __truediv__(self, other):
                return ("division", other)

            def __rtruediv__(self, other):
                return ("reflected division", other)

        with self.assertRaises(TypeError):
            div(ForeignInt(3), 2.0)
        with self.assertRaises(TypeError):
            div(2.0, ForeignInt(3))
        self.assertEqual(div(int(ForeignInt(3)), 2.0), 1.5)

    def test_native_float_division(self):
        for first, second in (
            (2.0, 3.0), (-2.0, 3), (2, -3.0),
            (-0.0, 2.0), (0.0, -2.0), (0, -2.0),
            (2.0, -math.inf), (math.inf, -2.0),
            (sys.float_info.max, 5e-324),
        ):
            with self.subTest(first=first, second=second):
                result = div(first, second)
                expected = first / second
                self.assertIs(type(result), float)
                self.assertEqual(result, expected)
                self.assertEqual(math.copysign(1.0, result), math.copysign(1.0, expected))

    def test_zero_and_nonfinite_division(self):
        for numerator, denominator, expected in (
            (3.0, -0.0, -math.inf), (-3.0, -0.0, math.inf),
            (3, -0.0, -math.inf), (3.0, 0.0, math.inf),
            (0.0, 0.0, math.nan), (math.nan, 0.0, math.nan),
            (math.inf, math.inf, math.nan), (math.nan, 2.0, math.nan),
        ):
            with self.subTest(numerator=numerator, denominator=denominator):
                result = div(numerator, denominator)
                if math.isnan(expected):
                    self.assertTrue(math.isnan(result))
                else:
                    self.assertEqual(result, expected)
        with self.assertRaisesRegex(ZeroDivisionError, "division by exact zero"):
            div(3, 0)
        with self.assertRaisesRegex(ZeroDivisionError, "division by exact zero"):
            div(3.0, 0)

    def test_huge_exact_operands_and_conversion_errors(self):
        huge = 10**1000
        self.assertEqual(div(huge, huge), 1)
        self.assertEqual(div(huge, 3), Fraction(huge, 3))
        for first, second in ((huge, 2.0), (2.0, huge)):
            with self.assertRaises(OverflowError):
                div(first, second)
        for value in (math.inf, -math.inf, math.nan):
            with self.assertRaisesRegex(ValueError, "no exact representation"):
                exact(value)
        with self.assertRaises(TypeError):
            exact(True)
