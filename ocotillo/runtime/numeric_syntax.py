"""Scheme number syntax, shared by `string->number` and the reader."""

from __future__ import annotations

import math
import re
from fractions import Fraction

from ocotillo.runtime.text import string_text
from ocotillo.runtime.exact_complex import ExactComplex, rectangular

_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


class Rational(Fraction):
    """Exact non-integer rational.

    Arithmetic on a `Rational` returns an `int` when the result is whole, so
    exact integers are always `int`. That lets compiled code use Python's own
    operators (see `Primitive` in `ocotillo.lang.ir`) without normalizing
    results afterward.
    """

    __slots__ = ()


def _normalizing(method):
    def operation(self, *args):
        result = method(self, *args)
        if isinstance(result, Fraction):
            if result.denominator == 1:
                return result.numerator
            if result.__class__ is not Rational:
                return Rational._from_coprime_ints(result.numerator, result.denominator)
        return result

    operation.__name__ = method.__name__
    return operation


for _name in (
    "__add__",
    "__radd__",
    "__sub__",
    "__rsub__",
    "__mul__",
    "__rmul__",
    "__truediv__",
    "__rtruediv__",
    "__mod__",
    "__rmod__",
    "__pow__",
    "__rpow__",
    "__neg__",
    "__pos__",
    "__abs__",
):
    setattr(Rational, _name, _normalizing(getattr(Fraction, _name)))
del _name


def _normalize(value):
    if isinstance(value, Fraction):
        if value.denominator == 1:
            return value.numerator
        if value.__class__ is not Rational:
            return Rational._from_coprime_ints(value.numerator, value.denominator)
    return value


# Python subclasses can override arithmetic, equality and conversion. Only
# these concrete representations belong to the Scheme number tower.
EXACT_REALS = (int, Rational, Fraction)
REALS = (*EXACT_REALS, float)
EXACT_NUMBERS = (*EXACT_REALS, ExactComplex)
NUMBERS = (*REALS, complex, ExactComplex)


def exact(value):
    if type(value) in EXACT_NUMBERS:
        return _normalize(value)
    if type(value) is complex:
        return rectangular(exact(value.real), exact(value.imag))
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError(f"exact: no exact representation of {value!r}")
        # Integral built-in floats convert exactly to an arbitrary-precision
        # int. Leave fractional values to Fraction.
        if value.is_integer():
            return int(value)
        return _normalize(Fraction(value))
    raise TypeError(f"exact: not a real number: {value!r}")


_RADIX_PREFIXES = {"b": 2, "o": 8, "d": 10, "x": 16}
_SPECIAL_FLOATS = {
    "+inf.0": math.inf,
    "-inf.0": -math.inf,
    "+nan.0": math.nan,
    "-nan.0": math.nan,
}
_DECIMAL = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([esfdl][+-]?\d+)?\Z")


def _parse_real(text, radix, exactness=None):
    if text in _SPECIAL_FLOATS:
        return _SPECIAL_FLOATS[text]
    if "/" in text:
        numerator_text, _, denominator_text = text.partition("/")
        numerator_value = _parse_integer(numerator_text, radix)
        denominator_value = _parse_integer(denominator_text, radix)
        if (
            numerator_value is None
            or denominator_value is None
            or denominator_text[:1] in "+-"
            or denominator_value == 0
        ):
            return None
        return _normalize(Fraction(numerator_value, denominator_value))
    integer = _parse_integer(text, radix)
    if integer is not None:
        return integer
    if radix == 10 and _DECIMAL.match(text):
        decimal = re.sub("[sfdl]", "e", text)
        if exactness == "e":
            return _normalize(Fraction(decimal))
        return float(decimal)
    return None


def _parse_integer(text, radix):
    body = text[1:] if text[:1] in "+-" else text
    if not body or any(char not in _DIGITS[:radix] for char in body):
        return None
    try:
        return int(text, radix)
    except ValueError:
        # Valid digits can still exceed Python's process-wide conversion
        # limit. Decimal can convert them without changing that limit.
        if radix == 10:
            from decimal import Decimal

            return int(Decimal(text))
        raise


def string_to_number(text, radix=10):
    if type(radix) is not int or not 2 <= radix <= 36:
        raise ValueError("string->number: expected an integer radix from 2 to 36")
    text = string_text(text, "string->number").lower()
    try:
        return _number(text, radix)
    except (ValueError, OverflowError):
        # Invalid contents (including non-finite exact conversions) are
        # failed reads. The argument contracts above still signal errors.
        return False


def _number(text, radix):
    exactness = None
    prefixed = False
    while len(text) >= 2 and text[0] == "#":
        prefix = text[1]
        if prefix in _RADIX_PREFIXES and not prefixed:
            prefixed = True
            radix = _RADIX_PREFIXES[prefix]
        elif prefix in "ei" and exactness is None:
            exactness = prefix
        else:
            return False
        text = text[2:]
    if "@" in text:
        import cmath

        magnitude, _, angle = text.partition("@")
        r = _read_component(magnitude, radix, exactness)
        theta = _read_component(angle, radix, exactness)
        if r is False or theta is False:
            return False
        if theta == 0 and type(theta) in EXACT_REALS:
            return r
        value = cmath.rect(r, theta)
        return exact(value) if exactness == "e" else value
    if text.endswith("i"):
        # In extended radices the letter i can itself be an integer digit.
        if radix > 18:
            scalar = _read_component(text, radix, exactness)
            if scalar is not False:
                return scalar
        body = text[:-1]
        # A separator sign belongs to the imaginary component. Signs inside
        # decimal exponents belong to the component currently being scanned.
        split = next(
            (
                i
                for i in range(1, len(body))
                if body[i] in "+-" and not (radix == 10 and body[i - 1] in "esfdl")
            ),
            0,
        )
        imag_text = body[split:]
        if not imag_text.startswith(("+", "-")):
            return False
        if imag_text in ("+", "-"):
            imag_text += "1"
        real = _read_component(body[:split] or "0", radix, exactness)
        imag = _read_component(imag_text, radix, exactness)
        if real is False or imag is False:
            return False
        return rectangular(real, imag)
    return _read_component(text, radix, exactness)


def _read_component(text, radix, exactness):
    value = _parse_real(text, radix, exactness)
    if value is None:
        return False
    if exactness == "e":
        return exact(value)
    if exactness == "i":
        return float(value)
    return value
