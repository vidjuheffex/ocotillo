"""Exact radix/fixed-point formatting shared by SRFI 159 and 166."""
from fractions import Fraction
import math

from ocotillo.runtime.exact_complex import ExactComplex
from ocotillo.runtime.pairs import Pair, list_to_py
from ocotillo.runtime.text import Character, MutableString, string_text

_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"
_MIRROR = {"(": ")", "[": "]", "{": "}", "<": ">"}


def _text(value):
    return value.value if isinstance(value, Character) else string_text(value, "numeric separator")


def _digits(n, radix):
    if n == 0:
        return "0"
    out = []
    while n:
        n, digit = divmod(n, radix)
        out.append(_DIGITS[digit])
    return "".join(reversed(out))


def _fixed(q, radix, precision):
    scale = radix ** precision
    n = round(q * scale)
    whole, part = divmod(n, scale)
    return _digits(whole, radix), _digits(part, radix).rjust(precision, "0") if precision else ""


def _group(digits, sizes, sep):
    if not sizes:
        return digits
    parts = []
    i = 0
    while digits:
        size = sizes[min(i, len(sizes) - 1)]
        parts.append(digits[-size:])
        digits = digits[:-size]
        i += 1
    return sep.join(reversed(parts))


def _group_sizes(rule):
    if rule is False:
        return ()
    sizes = (rule,) if type(rule) is int else tuple(list_to_py(rule)[0])
    if not sizes or any(type(n) is not int or n <= 0 for n in sizes):
        raise ValueError("comma-rule requires positive integer sizes")
    return sizes


def numeric_text(number, radix, precision, sign, comma_rule, comma_sep, decimal_sep,
                 decimal_align, legacy=False):
    if type(radix) is not int or not 2 <= radix <= 36:
        raise ValueError("numeric radix must be an integer between 2 and 36")
    if precision is not False and (type(precision) is not int or precision < 0):
        raise ValueError("precision must be a nonnegative integer or #f")
    groups = _group_sizes(comma_rule)
    decimal = ("," if comma_sep is not False and _text(comma_sep) == "." else ".") if decimal_sep is False else _text(decimal_sep)
    sep = ("." if decimal == "," else ",") if comma_sep is False else _text(comma_sep)

    def component(x, sign_rule):
        if isinstance(x, bool) or not isinstance(x, (int, Fraction, float)):
            raise TypeError("numeric expected a number")
        if isinstance(x, float):
            if math.isnan(x):
                return "+nan.0"
            if math.isinf(x):
                return "-inf.0" if x < 0 else "+inf.0"
        negative = x < 0 or (isinstance(x, float) and math.copysign(1.0, x) < 0)
        n = abs(x)
        suffix = ""
        if precision is False and isinstance(n, (int, Fraction)):
            q = Fraction(n)
            result = _group(_digits(q.numerator, radix), groups, sep)
            if q.denominator != 1:
                result += "/" + _group(_digits(q.denominator, radix), groups, sep)
        else:
            if isinstance(n, float):
                notation = repr(n)
                mantissa, marker, exponent = notation.partition("e")
                if radix == 10 and precision is False:
                    whole, dot, fraction = mantissa.partition(".")
                    # Preserve the inexact marker for integral mantissas.
                    if not dot:
                        dot, fraction = ".", "0"
                    result = _group(whole, groups, sep) + decimal + fraction
                    if marker:
                        result += marker + exponent
                else:
                    q = Fraction(notation) if radix == 10 else Fraction(n)
                    if (not legacy and radix == 10 and precision is not False
                            and precision > 0 and marker and int(exponent) < -precision):
                        q = Fraction(mantissa)
                        suffix = marker + exponent
                    places = 16 if precision is False else precision
                    whole, fraction = _fixed(q, radix, places)
                    if precision is False:
                        fraction = fraction.rstrip("0") or "0"
                    result = _group(whole, groups, sep)
                    if fraction:
                        result += decimal + fraction
                    result += suffix
            else:
                whole, fraction = _fixed(Fraction(n), radix, precision)
                result = _group(whole, groups, sep)
                if fraction:
                    result += decimal + fraction
        if negative:
            if isinstance(sign_rule, Pair):
                result = _text(sign_rule.car) + result + _text(sign_rule.cdr)
            elif isinstance(sign_rule, Character):
                ch = sign_rule.value
                result = ch + result + _MIRROR.get(ch, ch)
            else:
                result = "-" + result
        elif sign_rule is True:
            result = "+" + result
        if decimal_align is not False:
            pos = result.find(decimal)
            if pos < 0:
                pos = len(result)
            result = " " * max(0, decimal_align - pos - 1) + result
        return result

    if isinstance(number, (complex, ExactComplex)):
        real, imag = number.real, number.imag
        result = component(real, sign)
        if imag != 0:
            result += component(imag, True) + "i"
    else:
        result = component(number, sign)
    return MutableString(result)
