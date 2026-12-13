"""Integer-order cylindrical Bessel functions using portable arithmetic.

Small arguments: convergent power series (DLMF 10.2.2, 10.8.1/2).
Large arguments: optimally truncated Hankel expansion for base orders
(DLMF 10.17). Higher orders: stable recurrence, with backward
normalization for J_n when n exceeds x (DLMF 10.74).
No native extension or dynamically loaded library is required.
"""
from decimal import Decimal, localcontext
import math

_PI = Decimal("3.14159265358979323846264338327950288419716939937510582097494459230781640628620899")
_EULER = Decimal("0.57721566490153286060651209008240243104215933593992359880576723488486772677766467")
_ROOT2 = math.sqrt(2.0)


def _series(n, x):
    # J_n(x) series. Decimal precision keeps cancellation near roots from
    # destroying the binary64 result. Used only for small/moderate x or
    # orders much larger than x.
    with localcontext() as ctx:
        ctx.prec = 80
        ctx.Emin, ctx.Emax = -999999999, 999999999
        half = Decimal.from_float(x) / 2
        t = half * half
        term = Decimal(1)
        for k in range(1, n + 1):
            term *= half / k
            if term.is_zero():
                return 0.0
        total = term
        k = 0
        while True:
            k += 1
            term *= -t / (k * (n + k))
            updated = total + term
            if updated == total or term.is_zero():
                return float(updated)
            total = updated


def _small_base(x):
    # The harmonic-number series for Y_0 and its derivative give Y_1.
    # Evaluate J_0, J_1, Y_0 and Y_1 together in extended precision.
    with localcontext() as ctx:
        ctx.prec = 80
        d = Decimal.from_float(x)
        t = d * d / 4
        term = Decimal(1)
        j0 = term
        j1sum = term
        harmonic = Decimal(0)
        correction = derivative = Decimal(0)
        k = 0
        while True:
            k += 1
            term *= -t / (k * k)
            harmonic += Decimal(1) / k
            j0_new = j0 + term
            j1_new = j1sum + term / (k + 1)
            corr_new = correction - harmonic * term
            deriv_new = derivative - k * harmonic * term
            if (j0_new, j1_new, corr_new, deriv_new) == (j0, j1sum, correction, derivative):
                break
            j0, j1sum, correction, derivative = j0_new, j1_new, corr_new, deriv_new
        j1 = d * j1sum / 2
        log = (d / 2).ln() + _EULER
        factor = 2 / _PI
        y0 = factor * (log * j0 + correction)
        y1 = factor * (log * j1 - j0 / d - 2 * derivative / d)
        return tuple(map(float, (j0, j1, y0, y1)))


def _hankel(n, x):
    # Base orders only. Sum decreasing asymptotic terms and stop before
    # the divergent tail. Avoid computing x-phase directly at large x.
    p, q, term = 1.0, 0.0, 1.0
    mu = 4 * n * n
    for k in range(1, 100):
        updated = term * ((mu - (2*k - 1)**2) / (8.0 * k)) / x
        if abs(updated) > abs(term):
            break
        term = updated
        if k & 1:
            q += term if k % 4 == 1 else -term
        else:
            p += term if k % 4 == 0 else -term
        if abs(term) < 2e-17:
            break
    sine, cosine = math.sin(x), math.cos(x)
    c = (cosine + sine) / _ROOT2
    s = (sine - cosine) / _ROOT2
    if n == 1:
        c, s = s, -c
    factor = math.sqrt(2.0 / math.pi) / math.sqrt(x)
    return factor * (p*c - q*s), factor * (p*s + q*c)


def _base(x):
    if x <= 32.0:
        return _small_base(x)
    j0, y0 = _hankel(0, x)
    j1, y1 = _hankel(1, x)
    return j0, j1, y0, y1


def _forward(n, x, a, b):
    if n == 0:
        return a
    for k in range(1, n):
        a, b = b, (2.0 * k / x) * b - a
        if math.isinf(b):
            return b
    return b


def _backward(n, x, j0, j1):
    m = n + math.isqrt(80 * n) + 32
    a, b, target = 0.0, 1.0, 0.0
    for k in range(m, 0, -1):
        if k == n:
            target = b
        a, b = b, (2.0 * k / x) * b - a
        if abs(b) > 1e150:
            a, b, target = a * 1e-150, b * 1e-150, target * 1e-150
    return (target / b * j0) if abs(b) > abs(a) else (target / a * j1)


def first(n, x):
    if math.isnan(x):
        return x
    negative = bool(n & 1) and ((n < 0) != (math.copysign(1.0, x) < 0))
    n, x = abs(n), abs(x)
    if x == 0.0:
        result = 1.0 if n == 0 else 0.0
    elif math.isinf(x):
        result = 0.0
    elif n >= 800 and n > 4 * math.ceil(x):
        # From the absolute power-series bound and n! >= (n/e)**n:
        # x < n/4 implies |J_n(x)| < (e/8 * exp(1/64))**n.
        # This underflows for n >= 800, even for bignum orders.
        result = 0.0
    elif n > x and n > 32 and n * (math.log(x) - math.log(2.0)) - math.lgamma(n + 1.0) + (x / (n + 1)) * (x / 4) < -750:
        # Absolute bound on the series is below the smallest binary64.
        result = 0.0
    elif x <= 32.0 and n > 1:
        result = _series(n, x)
    else:
        j0, j1, _, _ = _base(x)
        result = _forward(n, x, j0, j1) if n <= x or n <= 1 else _backward(n, x, j0, j1)
    return -result if negative else result


def second(n, x):
    if math.isnan(x) or x < 0:
        return math.nan
    negative = n < 0 and bool(n & 1)
    n = abs(n)
    if x == 0.0:
        result = -math.inf
    elif math.isinf(x):
        result = 0.0
    else:
        _, _, y0, y1 = _base(x)
        result = _forward(n, x, y0, y1)
    return -result if negative else result
