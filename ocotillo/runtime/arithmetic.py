"""Variadic Scheme arithmetic and numeric comparison.

`(scheme base)` exports these procedures as `+`, `<`, and friends. The
compiler writes a call to one of them with Python's operator where the
result is the same (see `Primitive` in `ocotillo.lang.ir`).
"""

from __future__ import annotations

import math
from fractions import Fraction

from ocotillo.runtime.numeric_syntax import ExactComplex, _normalize

_EXACT_TYPES = (int, Fraction)

_NO_ARGUMENT = object()


def add(first=0, second=0, *rest):
    result = first + second
    for value in rest:
        result = result + value
    return _normalize(result) if result.__class__ is Fraction else result


def sub(first, second=_NO_ARGUMENT, *rest):
    if second is _NO_ARGUMENT:
        result = -first
    else:
        result = first - second
        for value in rest:
            result = result - value
    return _normalize(result) if result.__class__ is Fraction else result


def mul(first=1, second=1, *rest):
    result = first * second
    for value in rest:
        result = result * value
    return _normalize(result) if result.__class__ is Fraction else result


def _divide(first, second):
    if first.__class__ is int and second.__class__ is int:
        if second == 0:
            raise ZeroDivisionError("/: division by exact zero")
        if first % second == 0:
            return first // second
        return _normalize(Fraction(first, second))
    # Built-in inexact operands cannot both be exact. Skip the generic
    # exactness dispatch for these native pairs, but still handle division
    # by zero in the common checked path below. Foreign numeric types retain
    # the original isinstance checks and operator dispatch.
    first_type, second_type = type(first), type(second)
    native_inexact = (
        first_type is float and (second_type is float or second_type is int)
        or first_type is int and second_type is float
    )
    if not native_inexact and isinstance(first, _EXACT_TYPES) and isinstance(second, _EXACT_TYPES):
        if second == 0:
            raise ZeroDivisionError("/: division by exact zero")
        return _normalize(Fraction(first) / Fraction(second))
    try:
        return first / second
    except ZeroDivisionError:
        if isinstance(first, (ExactComplex, complex)) or isinstance(second, (ExactComplex, complex)):
            raise
        numerator = float(first)
        if numerator == 0 or math.isnan(numerator):
            return math.nan
        return math.copysign(math.inf, numerator) * math.copysign(1.0, second)


def div(first, *rest):
    if len(rest) == 1:
        return _divide(first, rest[0])
    if not rest:
        return _divide(1, first)
    result = first
    for value in rest:
        result = _divide(result, value)
    return result


def _chain(compare, first, second, rest):
    if not compare(first, second):
        return False
    previous = second
    for value in rest:
        if not compare(previous, value):
            return False
        previous = value
    return True


def num_eq(first, second, *rest):
    if not rest:
        return first == second
    return _chain(lambda a, b: a == b, first, second, rest)


def num_lt(first, second, *rest):
    if not rest:
        return first < second
    return _chain(lambda a, b: a < b, first, second, rest)


def num_gt(first, second, *rest):
    if not rest:
        return first > second
    return _chain(lambda a, b: a > b, first, second, rest)


def num_le(first, second, *rest):
    if not rest:
        return first <= second
    return _chain(lambda a, b: a <= b, first, second, rest)


def num_ge(first, second, *rest):
    if not rest:
        return first >= second
    return _chain(lambda a, b: a >= b, first, second, rest)
