"""SRFI 144 binary64 flonums.

Python's libm supplies elementary and special functions. Normalize
domain and overflow behavior to IEEE results. The fallback FMA uses
exact binary rational operands and rounds the completed expression once.
"""
from fractions import Fraction
from functools import reduce, wraps
import math
import operator
import sys

from ocotillo.runtime.control_runtime import values
from ocotillo.runtime import bessel
from ocotillo.runtime.flonum_capabilities import FL_FAST_FMA

FL_GREATEST = sys.float_info.max
FL_LEAST = math.ulp(0.0)
FL_EPSILON = sys.float_info.epsilon
FL_EXP_ZERO = -(1 << 31)
FL_EXP_NAN = -(1 << 31)
_INF = math.inf
_NAN = math.nan
_NATIVE_FMA = getattr(math, "fma", None)


def flonum_q(x):
    return type(x) is float


def _fl(x):
    if not flonum_q(x):
        raise TypeError("expected flonum")
    return x


def _int(x):
    if type(x) is not int:
        raise TypeError("expected exact integer")
    return x


def _float(x):
    try:
        return float(x)
    except OverflowError:
        return -_INF if x < 0 else _INF


def flonum(x):
    if isinstance(x, bool) or not isinstance(x, (float, int, Fraction)):
        raise TypeError("flonum: expected real number")
    return _float(x)


def _checked(proc):
    @wraps(proc)
    def call(*args):
        return proc(*map(_fl, args))
    return call


def _unary(proc, *, overflow_sign=False):
    @_checked
    def call(x):
        try:
            return proc(x)
        except ValueError:
            return _NAN
        except OverflowError:
            return math.copysign(_INF, x) if overflow_sign else _INF
    return call


def _compare(op):
    def call(x, y, *rest):
        args = tuple(map(_fl, (x, y, *rest)))
        return all(op(a, b) for a, b in zip(args, args[1:]))
    return call


fl_eq = _compare(operator.eq)
fl_lt = _compare(operator.lt)
fl_gt = _compare(operator.gt)
fl_le = _compare(operator.le)
fl_ge = _compare(operator.ge)
flcopysign = _checked(math.copysign)


@_checked
def fladjacent(x, y):
    return math.nextafter(x, y)


def make_flonum(x, n):
    x, n = _fl(x), _int(n)
    if not math.isfinite(x) or x == 0.0:
        return x
    # Avoid overflowing the host integer parameter of ldexp.
    if n > 2200:
        return math.copysign(_INF, x)
    if n < -2200:
        return math.copysign(0.0, x)
    try:
        return math.ldexp(x, n)
    except OverflowError:
        return math.copysign(_INF, x)


@_checked
def flinteger_fraction(x):
    fraction, integer = math.modf(x)
    return values(integer, fraction)


@_checked
def flexponent(x):
    if x == 0.0:
        return -_INF
    if math.isinf(x):
        return _INF
    if math.isnan(x):
        return x
    return float(math.frexp(x)[1] - 1)


@_checked
def flinteger_exponent(x):
    if x == 0.0:
        return FL_EXP_ZERO
    if math.isnan(x):
        return FL_EXP_NAN
    if math.isinf(x):
        return (1 << 31) - 1
    return math.frexp(x)[1] - 1


@_checked
def flnormalized_fraction_exponent(x):
    return values(*math.frexp(x))


@_checked
def flsign_bit(x):
    return int(math.copysign(1.0, x) < 0)


@_checked
def flunordered_q(x, y):
    return math.isnan(x) or math.isnan(y)


def _extreme(items, maximum):
    args = tuple(map(_fl, items))
    if not args:
        return -_INF if maximum else _INF
    finite = [x for x in args if not math.isnan(x)]
    if not finite:
        return args[0]
    result = (max if maximum else min)(finite)
    if result == 0.0:
        signs = [math.copysign(1.0, x) for x in finite if x == 0.0]
        return math.copysign(0.0, (max if maximum else min)(signs))
    return result


def flmax(*args):
    return _extreme(args, True)


def flmin(*args):
    return _extreme(args, False)


flinteger_q = _checked(float.is_integer)
flzero_q = _checked(lambda x: x == 0.0)
flpositive_q = _checked(lambda x: x > 0.0)
flnegative_q = _checked(lambda x: x < 0.0)
flfinite_q = _checked(math.isfinite)
flinfinite_q = _checked(math.isinf)
flnan_q = _checked(math.isnan)


@_checked
def flodd_q(x):
    if not x.is_integer():
        raise ValueError("flodd?: expected integral flonum")
    return bool(int(x) & 1)


def fleven_q(x):
    return not flodd_q(x)


@_checked
def flnormalized_q(x):
    return math.isfinite(x) and abs(x) >= sys.float_info.min


@_checked
def fldenormalized_q(x):
    return 0.0 < abs(x) < sys.float_info.min


def fladd(*args):
    args = tuple(map(_fl, args))
    return reduce(operator.add, args) if args else 0.0


def flmul(*args):
    args = tuple(map(_fl, args))
    return reduce(operator.mul, args) if args else 1.0


def flsub(x, *rest):
    args = tuple(map(_fl, (x, *rest)))
    return reduce(operator.sub, args) if rest else -args[0]


def _div(x, y):
    if y == 0.0:
        if x == 0.0 or math.isnan(x):
            return _NAN
        return math.copysign(_INF, math.copysign(1.0, x) * math.copysign(1.0, y))
    return x / y


def fldiv(x, *rest):
    args = tuple(map(_fl, (x, *rest)))
    return reduce(_div, args) if rest else _div(1.0, args[0])


def flfma(x, y, z):
    # Avoid two variadic flonum dispatches, and give the host FMA a direct
    # path for common finite inputs. Python converts IEEE invalid and overflow
    # results into exceptions; restore the Scheme/IEEE results.
    if type(x) is not float or type(y) is not float or type(z) is not float:
        raise TypeError("expected flonum")
    if _NATIVE_FMA is not None:
        try:
            return _NATIVE_FMA(x, y, z)
        except ValueError:
            return _NAN
        except OverflowError:
            return math.copysign(_INF, x * y)
    # Exact-rational fallback, including Python 3.12 and the browser.
    if not (math.isfinite(x) and math.isfinite(y)) or x == 0.0 or y == 0.0:
        return x * y + z
    if not math.isfinite(z):
        return z
    return _float(Fraction(x) * Fraction(y) + Fraction(z))


flabs = _checked(abs)
flabsdiff = _checked(lambda x, y: abs(x - y))


@_checked
def flposdiff(x, y):
    if math.isnan(x) or math.isnan(y):
        return _NAN
    return x - y if x > y else 0.0


flsgn = _checked(lambda x: math.copysign(1.0, x))


@_checked
def flnumerator(x):
    if not math.isfinite(x) or x == 0.0:
        return x
    return _float(x.as_integer_ratio()[0])


@_checked
def fldenominator(x):
    if math.isnan(x):
        return x
    if math.isinf(x):
        return 1.0
    return _float(x.as_integer_ratio()[1])


def _rounder(op):
    @_checked
    def call(x):
        if not math.isfinite(x):
            return x
        return math.copysign(float(abs(op(x))), x)
    return call


flfloor = _rounder(math.floor)
flceiling = _rounder(math.ceil)
flround = _rounder(round)
fltruncate = _rounder(math.trunc)

flexp = _unary(math.exp)
flexp2 = _unary(math.exp2)
flexpm1 = _unary(math.expm1)
flsquare = _checked(lambda x: x * x)
flsqrt = _unary(math.sqrt)
flcbrt = _unary(math.cbrt)
@_checked
def flhypot(x, y):
    return math.hypot(x, y)


@_checked
def flexpt(x, y):
    try:
        return math.pow(x, y)
    except ValueError:
        if x == 0.0 and y < 0.0:
            odd = math.isfinite(y) and y.is_integer() and bool(int(y) & 1)
            return math.copysign(_INF, x) if odd else _INF
        return _NAN
    except OverflowError:
        odd = math.isfinite(y) and y.is_integer() and bool(int(y) & 1)
        return math.copysign(_INF, x) if odd else _INF


def _logarithm(proc, pole=0.0):
    @_checked
    def call(x):
        if x == pole:
            return -_INF
        if x < pole:
            return _NAN
        return proc(x)
    return call


fllog = _logarithm(math.log)
fllog2 = _logarithm(math.log2)
fllog10 = _logarithm(math.log10)
fllog1p = _logarithm(math.log1p, -1.0)


def make_fllog_base(x):
    x = _fl(x)
    if x <= 1.0:
        raise ValueError("logarithm base must exceed one")
    if x == 2.0:
        return fllog2
    if x == 10.0:
        return fllog10
    divisor = fllog(x)
    return lambda y: _div(fllog(y), divisor)


flsin = _unary(math.sin)
flcos = _unary(math.cos)
fltan = _unary(math.tan)
flasin = _unary(math.asin)
flacos = _unary(math.acos)


def flatan(y, *rest):
    y = _fl(y)
    if not rest:
        return math.atan(y)
    if len(rest) != 1:
        raise TypeError("flatan expects one or two arguments")
    return math.atan2(y, _fl(rest[0]))


flsinh = _unary(math.sinh, overflow_sign=True)
flcosh = _unary(math.cosh)
fltanh = _unary(math.tanh)
flasinh = _unary(math.asinh)
flacosh = _unary(math.acosh)


@_checked
def flatanh(x):
    if abs(x) == 1.0:
        return math.copysign(_INF, x)
    if abs(x) > 1.0:
        return _NAN
    return math.atanh(x)


@_checked
def flquotient(x, y):
    if not (math.isfinite(x) and math.isfinite(y)) or y == 0.0:
        return fltruncate(_div(x, y))
    # Truncate the quotient before rounding it to binary64. A rounded
    # division can land on the next integer (e.g. 0.5 / 0.1).
    q = int(Fraction(x) / Fraction(y))
    if q == 0:
        return math.copysign(0.0, math.copysign(1.0, x) * math.copysign(1.0, y))
    return _float(q)


@_checked
def flremainder(x, y):
    try:
        return math.fmod(x, y)
    except ValueError:
        return _NAN


@_checked
def flremquo(x, y):
    if not math.isfinite(x) or y == 0.0 or math.isnan(y):
        return values(_NAN, 0)
    if math.isinf(y):
        return values(x, 0)
    # Rounding the exact quotient to even avoids losing low bits even
    # when x/y itself is too large for binary64.
    q = round(Fraction(x) / Fraction(y))
    low = abs(q) & 7
    return values(math.remainder(x, y), -low if q < 0 else low)


@_checked
def flgamma(x):
    if x == 0.0:
        return math.copysign(_INF, x)
    try:
        return math.gamma(x)
    except ValueError:
        return _NAN
    except OverflowError:
        # The gamma function diverges negatively just below zero.
        if x < 0.0:
            return math.copysign(_INF, -1.0 if math.floor(-x) % 2 == 0 else 1.0)
        return _INF


@_checked
def flloggamma(x):
    if math.isnan(x):
        return values(x, 1.0)
    if x == 0.0:
        return values(_INF, math.copysign(1.0, x))
    if x < 0.0 and math.isfinite(x) and not x.is_integer():
        # Gamma changes sign between consecutive nonpositive poles.
        sign = -1.0 if math.floor(-x) % 2 == 0 else 1.0
    else:
        sign = 1.0
    try:
        magnitude = math.lgamma(x)
    except (ValueError, OverflowError):
        magnitude = _INF
    return values(magnitude, sign)


def flfirst_bessel(n, x):
    return bessel.first(_int(n), _fl(x))


def flsecond_bessel(n, x):
    return bessel.second(_int(n), _fl(x))


flerf = _unary(math.erf)
flerfc = _unary(math.erfc)
