"""Variadic Scheme arithmetic and numeric comparison.

`(scheme base)` exports these procedures as `+`, `<`, and friends. The
compiler writes a call to one of them with Python's operator where the
result is the same (see `Primitive` in `ocotillo.lang.ir`).
"""

from __future__ import annotations

import math
import operator
from fractions import Fraction

from ocotillo.runtime.numeric_syntax import (
    EXACT_REALS, NUMBERS, REALS, ExactComplex, _normalize,
)

_NO_ARGUMENT = object()


def check_number(value, who):
    if type(value) not in NUMBERS:
        raise TypeError(f"{who}: expected a number, got {type(value).__name__}")
    return value


def check_real(value, who):
    if type(value) not in REALS:
        raise TypeError(f"{who}: expected a real number, got {type(value).__name__}")
    return value


def add(first=0, second=_NO_ARGUMENT, *rest):
    if type(first) is int and type(second) is int and not rest:
        return first + second
    if type(first) is float and type(second) is float and not rest:
        return first + second
    if type(first) is not int and type(first) is not float:
        check_number(first, "+")
    if second is _NO_ARGUMENT:
        return first
    if type(second) is not int and type(second) is not float:
        check_number(second, "+")
    result = first + second
    for value in rest:
        result = result + check_number(value, "+")
    return _normalize(result) if result.__class__ is Fraction else result


def sub(first, second=_NO_ARGUMENT, *rest):
    if type(first) is int and type(second) is int and not rest:
        return first - second
    if type(first) is float and type(second) is float and not rest:
        return first - second
    if type(first) is not int and type(first) is not float:
        check_number(first, "-")
    if second is _NO_ARGUMENT:
        result = -first
    else:
        if type(second) is not int and type(second) is not float:
            check_number(second, "-")
        result = first - second
        for value in rest:
            result = result - check_number(value, "-")
    return _normalize(result) if result.__class__ is Fraction else result


def mul(first=1, second=_NO_ARGUMENT, *rest):
    if type(first) is int and type(second) is int and not rest:
        return first * second
    if type(first) is float and type(second) is float and not rest:
        return first * second
    if type(first) is not int and type(first) is not float:
        check_number(first, "*")
    if second is _NO_ARGUMENT:
        return first
    if type(second) is not int and type(second) is not float:
        check_number(second, "*")
    result = first * second
    for value in rest:
        result = result * check_number(value, "*")
    return _normalize(result) if result.__class__ is Fraction else result


def _divide(first, second):
    if type(first) is int and type(second) is int:
        if second == 0:
            raise ZeroDivisionError("/: division by exact zero")
        if first % second == 0:
            return first // second
        return _normalize(Fraction(first, second))
    check_number(first, "/")
    check_number(second, "/")
    if type(second) in EXACT_REALS and second == 0:
        raise ZeroDivisionError("/: division by exact zero")
    if type(first) in EXACT_REALS and type(second) in EXACT_REALS:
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


def _chain(compare, check, who, first, second, rest):
    # Validate even the operands beyond a failed comparison.
    result = compare(first, second)
    for value in rest:
        check(value, who)
        result = result and compare(second, value)
        second = value
    return result


def num_eq(first, second, *rest):
    if type(first) is not int and type(first) is not float:
        check_number(first, "=")
    if type(second) is not int and type(second) is not float:
        check_number(second, "=")
    if not rest:
        return first == second
    return _chain(operator.eq, check_number, "=", first, second, rest)


def num_lt(first, second, *rest):
    if type(first) is not int and type(first) is not float:
        check_real(first, "<")
    if type(second) is not int and type(second) is not float:
        check_real(second, "<")
    if not rest:
        return first < second
    return _chain(operator.lt, check_real, "<", first, second, rest)


def num_gt(first, second, *rest):
    if type(first) is not int and type(first) is not float:
        check_real(first, ">")
    if type(second) is not int and type(second) is not float:
        check_real(second, ">")
    if not rest:
        return first > second
    return _chain(operator.gt, check_real, ">", first, second, rest)


def num_le(first, second, *rest):
    if type(first) is not int and type(first) is not float:
        check_real(first, "<=")
    if type(second) is not int and type(second) is not float:
        check_real(second, "<=")
    if not rest:
        return first <= second
    return _chain(operator.le, check_real, "<=", first, second, rest)


def num_ge(first, second, *rest):
    if type(first) is not int and type(first) is not float:
        check_real(first, ">=")
    if type(second) is not int and type(second) is not float:
        check_real(second, ">=")
    if not rest:
        return first >= second
    return _chain(operator.ge, check_real, ">=", first, second, rest)


PRIMITIVES = {
    "+": add, "-": sub, "*": mul, "==": num_eq,
    "<": num_lt, ">": num_gt, "<=": num_le, ">=": num_ge,
}
