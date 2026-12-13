"""SRFI 143 signed 63-bit fixnum arithmetic, independent of host word size."""
from functools import reduce
from math import isqrt
import operator

from ocotillo.runtime.control_runtime import values

FX_WIDTH = 63
FX_LEAST = -(1 << (FX_WIDTH - 1))
FX_GREATEST = -FX_LEAST - 1
_MODULUS = 1 << FX_WIDTH


def fixnum_q(value):
    return type(value) is int and FX_LEAST <= value <= FX_GREATEST


def _fx(value):
    if type(value) is not int:
        raise TypeError("expected exact fixnum")
    if not fixnum_q(value):
        raise OverflowError("fixnum out of range")
    return value


def _comparison(op, items):
    items = tuple(map(_fx, items))
    return all(op(a, b) for a, b in zip(items, items[1:]))


def fx_eq(*items):
    return _comparison(operator.eq, items)


def fx_lt(*items):
    return _comparison(operator.lt, items)


def fx_gt(*items):
    return _comparison(operator.gt, items)


def fx_le(*items):
    return _comparison(operator.le, items)


def fx_ge(*items):
    return _comparison(operator.ge, items)


def fxzero_q(x):
    return _fx(x) == 0


def fxpositive_q(x):
    return _fx(x) > 0


def fxnegative_q(x):
    return _fx(x) < 0


def fxodd_q(x):
    return bool(_fx(x) & 1)


def fxeven_q(x):
    return not fxodd_q(x)


def fxmax(x, *rest):
    return max(map(_fx, (x, *rest)))


def fxmin(x, *rest):
    return min(map(_fx, (x, *rest)))


def fxadd(a, b):
    return _fx(_fx(a) + _fx(b))


def fxsub(a, b):
    return _fx(_fx(a) - _fx(b))


def fxneg(a):
    return _fx(-_fx(a))


def fxmul(a, b):
    return _fx(_fx(a) * _fx(b))


def _quotient(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def fxquotient(a, b):
    return _fx(_quotient(_fx(a), _fx(b)))


def fxremainder(a, b):
    a, b = _fx(a), _fx(b)
    return _fx(a - b * _quotient(a, b))


def fxabs(a):
    return _fx(abs(_fx(a)))


def fxsquare(a):
    return fxmul(a, a)


def fxsqrt(a):
    a = _fx(a)
    root = isqrt(a)
    return values(root, a - root * root)


def _carry(total):
    q, r = divmod(total - FX_LEAST, _MODULUS)
    return values(_fx(r + FX_LEAST), _fx(q))


def fxadd_carry(a, b, c):
    return _carry(_fx(a) + _fx(b) + _fx(c))


def fxsub_carry(a, b, c):
    return _carry(_fx(a) - _fx(b) - _fx(c))


def fxmul_carry(a, b, c):
    return _carry(_fx(a) * _fx(b) + _fx(c))


def fxnot_(x):
    return ~_fx(x)


def fxand_(*items):
    return reduce(operator.and_, map(_fx, items), -1)


def fxior_(*items):
    return reduce(operator.or_, map(_fx, items), 0)


def fxxor_(*items):
    return reduce(operator.xor, map(_fx, items), 0)


def fxshift(x, count):
    x, count = _fx(x), _fx(count)
    if abs(count) >= FX_WIDTH:
        raise ValueError("fixnum shift count exceeds width - 1")
    return _fx(x << count) if count >= 0 else x >> -count


def fxshift_left(x, count):
    if _fx(count) < 0:
        raise ValueError("negative left shift count")
    return fxshift(x, count)


def fxshift_right(x, count):
    if _fx(count) < 0:
        raise ValueError("negative right shift count")
    return fxshift(x, -count)


def _unsigned_difference(x):
    x = _fx(x)
    return x if x >= 0 else ~x


def fxbit_count(x):
    return _unsigned_difference(x).bit_count()


def fxlength_(x):
    return _unsigned_difference(x).bit_length()


def fxif_(mask, a, b):
    mask, a, b = _fx(mask), _fx(a), _fx(b)
    return (mask & a) | (~mask & b)


def _position(index):
    if not 0 <= _fx(index) < FX_WIDTH:
        raise ValueError("bit index outside fixnum width")
    return index


def fxbit_set_q(index, x):
    return bool((_fx(x) >> _position(index)) & 1)


def fxcopy_bit(index, x, bit):
    if type(bit) is not bool:
        raise TypeError("expected boolean bit")
    x, index = _fx(x), _position(index)
    mask = 1 << index
    return _fx(x | mask if bit else x & ~mask)


def fxfirst_set_bit(x):
    x = _fx(x)
    return (x & -x).bit_length() - 1


def _bounds(start, end):
    start, end = _fx(start), _fx(end)
    if not 0 <= start <= end:
        raise ValueError("invalid bit-field bounds")
    return end - start


def fxbit_field(x, start, end):
    width = _bounds(start, end)
    shifted = _fx(x) >> start
    if shifted >= 0 and width >= shifted.bit_length():
        return shifted
    if width >= FX_WIDTH:
        raise OverflowError("bit field does not fit a fixnum")
    return _fx(shifted & ((1 << width) - 1))


def _permute_field(x, start, end, destination):
    # A signed integer has only finitely many bits different from its
    # infinite sign extension. Permute those bits, not a giant bit mask.
    # This also handles legal fields far outside the fixnum width.
    difference = _unsigned_difference(x)
    result = 0
    while difference:
        bit = difference & -difference
        index = bit.bit_length() - 1
        difference ^= bit
        target = destination(index) if start <= index < end else index
        if target >= FX_WIDTH - 1:
            raise OverflowError("bit field result does not fit a fixnum")
        result |= 1 << target
    return result if x >= 0 else ~result


def fxbit_field_rotate(x, count, start, end):
    width, count = _bounds(start, end), _fx(count)
    if width == 0:
        return _fx(x)
    return _permute_field(x, start, end,
                          lambda i: start + (i - start + count) % width)


def fxbit_field_reverse(x, start, end):
    _bounds(start, end)
    return _permute_field(x, start, end, lambda i: start + end - i - 1)
