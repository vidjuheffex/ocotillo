"""SRFI 13 adapters for the shared string algorithms."""

from ocotillo.runtime import srfi152_runtime as shared
from ocotillo.runtime.srfi14_runtime import char_set_contains_q, char_set_q
from ocotillo.runtime.string_runtime import char_whitespace_q
from ocotillo.runtime.text import Character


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
