"""SRFI 13 adapters for the shared string algorithms."""

from ocotillo.runtime import srfi152_runtime as shared
from ocotillo.runtime.srfi14_runtime import char_set_contains_q, char_set_q
from ocotillo.runtime.string_algorithms import _common_length
from ocotillo.runtime.string_runtime import _range, char_whitespace_q
from ocotillo.runtime.text import Character, string_text


def criterion(value):
    """Normalize SRFI 13 character, character-set and procedure criteria."""
    if isinstance(value, Character):
        return lambda char: char == value
    if char_set_q(value):
        return lambda char: char_set_contains_q(value, char)
    if callable(value):
        return value
    raise TypeError("expected a character, character set or procedure")


def string_every(pred, s, start=0, end=None):
    return shared.string_every(criterion(pred), s, start, end)


def string_any(pred, s, start=0, end=None):
    return shared.string_any(criterion(pred), s, start, end)


def string_index(s, pred, start=0, end=None):
    return shared.string_index(s, criterion(pred), start, end)


def string_index_right(s, pred, start=0, end=None):
    return shared.string_index_right(s, criterion(pred), start, end)


def string_skip(s, pred, start=0, end=None):
    return shared.string_skip(s, criterion(pred), start, end)


def string_skip_right(s, pred, start=0, end=None):
    return shared.string_skip_right(s, criterion(pred), start, end)


def string_count(s, pred, start=0, end=None):
    return shared.string_count(s, criterion(pred), start, end)


def string_filter(pred, s, start=0, end=None):
    return shared.string_filter(criterion(pred), s, start, end)


def string_delete(pred, s, start=0, end=None):
    return shared.string_remove(criterion(pred), s, start, end)


def string_trim(s, pred=char_whitespace_q, start=0, end=None):
    return shared.string_trim(s, criterion(pred), start, end)


def string_trim_right(s, pred=char_whitespace_q, start=0, end=None):
    return shared.string_trim_right(s, criterion(pred), start, end)


def string_trim_both(s, pred=char_whitespace_q, start=0, end=None):
    return shared.string_trim_both(s, criterion(pred), start, end)


def _compare(s1, s2, start1=0, end1=None, start2=0, end2=None, *, insensitive=False):
    a = string_text(s1, "string comparison")
    b = string_text(s2, "string comparison")
    start1, end1 = _range(a, start1, end1, "string comparison")
    start2, end2 = _range(b, start2, end2, "string comparison")
    a, b = a[start1:end1], b[start2:end2]
    if insensitive:
        a, b = a.lower(), b.lower()
    n = _common_length(a, b)
    return (a > b) - (a < b), start1 + n


def string_compare(s1, s2, less, equal, greater, *bounds):
    order, index = _compare(s1, s2, *bounds)
    return (less, equal, greater)[order + 1](index)


def string_compare_ci(s1, s2, less, equal, greater, *bounds):
    order, index = _compare(s1, s2, *bounds, insensitive=True)
    return (less, equal, greater)[order + 1](index)


def _relation(predicate, insensitive=False):
    def compare(s1, s2, *bounds):
        order, index = _compare(s1, s2, *bounds, insensitive=insensitive)
        return index if predicate(order) else False
    return compare


string_eq = _relation(lambda n: n == 0)
string_ne = _relation(lambda n: n != 0)
string_lt = _relation(lambda n: n < 0)
string_gt = _relation(lambda n: n > 0)
string_le = _relation(lambda n: n <= 0)
string_ge = _relation(lambda n: n >= 0)
string_ci_eq = _relation(lambda n: n == 0, True)
string_ci_ne = _relation(lambda n: n != 0, True)
string_ci_lt = _relation(lambda n: n < 0, True)
string_ci_gt = _relation(lambda n: n > 0, True)
string_ci_le = _relation(lambda n: n <= 0, True)
string_ci_ge = _relation(lambda n: n >= 0, True)
