"""Semantics of native numeric paths and their Python interop fallbacks."""

import math
import sys
import unittest
from fractions import Fraction

from ocotillo.runtime.arithmetic import div
from ocotillo.runtime.numeric_syntax import exact, Rational


class NumericRuntimeTests(unittest.TestCase):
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

    def test_float_subclasses_keep_existing_protocols(self):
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
        self.assertEqual(exact(value), Fraction(7, 2))
        self.assertEqual(div(value, 2.0), ("division", 2.0))
        self.assertEqual(div(2.0, value), ("reflected division", 2.0))

    def test_mixed_native_and_foreign_integer(self):
        class ForeignInt(int):
            def __truediv__(self, other):
                return ("division", other)

            def __rtruediv__(self, other):
                return ("reflected division", other)

        self.assertEqual(div(ForeignInt(3), 2.0), ("division", 2.0))
        self.assertEqual(div(2.0, ForeignInt(3)), 2.0 / ForeignInt(3))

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
            (3, -0.0, -math.inf), (3.0, 0, math.inf),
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
