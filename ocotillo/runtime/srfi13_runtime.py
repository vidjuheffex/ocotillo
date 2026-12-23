"""SRFI 13 adapters for the shared string algorithms."""

from ocotillo.runtime import srfi152_runtime as shared
from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.pairs import py_to_list
from ocotillo.runtime.srfi14_runtime import GRAPHIC, WHITESPACE, char_set_contains_q, char_set_q
from ocotillo.runtime.string_algorithms import _common_length
from ocotillo.runtime.string_runtime import (
    _mutable, _range, char_downcase, char_eq_q, char_upcase,
    string_append, string_copy_bang,
)
from ocotillo.runtime.text import Character, MutableString, char_text, string_text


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


def string_trim(s, pred=WHITESPACE, start=0, end=None):
    return shared.string_trim(s, criterion(pred), start, end)


def string_trim_right(s, pred=WHITESPACE, start=0, end=None):
    return shared.string_trim_right(s, criterion(pred), start, end)


def string_trim_both(s, pred=WHITESPACE, start=0, end=None):
    return shared.string_trim_both(s, criterion(pred), start, end)


def _compare(s1, s2, start1=0, end1=None, start2=0, end2=None, *, insensitive=False):
    a = string_text(s1, "string comparison")
    b = string_text(s2, "string comparison")
    start1, end1 = _range(a, start1, end1, "string comparison")
    start2, end2 = _range(b, start2, end2, "string comparison")
    a, b = a[start1:end1], b[start2:end2]
    if insensitive:
        a, b = _fold_chars(a), _fold_chars(b)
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
        order, _ = _compare(s1, s2, *bounds, insensitive=insensitive)
        return predicate(order)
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


def _bounded(s, start, end):
    text = string_text(s, "string operation")
    start, end = _range(text, start, end, "string operation")
    return text[start:end]


def _fold_chars(text):
    # Keep one code point per input character for index-returning operations.
    return "".join(char_downcase(char_upcase(Character(c))).value for c in text)


def string_prefix_length_ci(s1, s2, start1=0, end1=None, start2=0, end2=None):
    a = _fold_chars(_bounded(s1, start1, end1))
    b = _fold_chars(_bounded(s2, start2, end2))
    return _common_length(a, b)


def string_suffix_length_ci(s1, s2, start1=0, end1=None, start2=0, end2=None):
    a = _fold_chars(_bounded(s1, start1, end1))
    b = _fold_chars(_bounded(s2, start2, end2))
    return _common_length(a[::-1], b[::-1])


def string_prefix_ci_q(s1, s2, start1=0, end1=None, start2=0, end2=None):
    return _fold_chars(_bounded(s2, start2, end2)).startswith(
        _fold_chars(_bounded(s1, start1, end1)))


def string_suffix_ci_q(s1, s2, start1=0, end1=None, start2=0, end2=None):
    return _fold_chars(_bounded(s2, start2, end2)).endswith(
        _fold_chars(_bounded(s1, start1, end1)))


def string_contains_ci(s1, s2, start1=0, end1=None, start2=0, end2=None):
    a = _fold_chars(_bounded(s1, start1, end1))
    b = _fold_chars(_bounded(s2, start2, end2))
    index = a.find(b)
    return start1 + index if index >= 0 else False


def string_hash(s, bound=0, start=0, end=None):
    if type(bound) is not int or bound < 0:
        raise ValueError("expected a nonnegative exact integer hash bound")
    result = 0
    modulus = bound or (1 << 30)
    for char in _bounded(s, start, end):
        result = (result * 31 + ord(char)) % modulus
    return result


def string_hash_ci(s, bound=0, start=0, end=None):
    return string_hash(_fold_chars(_bounded(s, start, end)), bound)


def string_map(proc, s, start=0, end=None):
    return MutableString("".join(
        char_text(proc(Character(c)), "string-map")
        for c in _bounded(s, start, end)))


def string_for_each(proc, s, start=0, end=None):
    for c in _bounded(s, start, end):
        proc(Character(c))


def string_for_each_index(proc, s, start=0, end=None):
    for i in range(*_range(string_text(s, "string-for-each-index"),
                           start, end, "string-for-each-index")):
        proc(i)


def _overwrite(s, start, end, transform):
    target = _mutable(s, "string mutation")
    start, end = _range(target, start, end, "string mutation")
    target.replace_range(start, end, transform(target.data[start:end]))
    return target


def string_map_bang(proc, s, start=0, end=None):
    return _overwrite(s, start, end, lambda text: "".join(
        char_text(proc(Character(c)), "string-map!") for c in text))


def string_reverse(s, start=0, end=None):
    return MutableString(_bounded(s, start, end)[::-1])


def string_reverse_bang(s, start=0, end=None):
    return _overwrite(s, start, end, lambda text: text[::-1])


def substring_shared(s, start=0, end=None):
    text = string_text(s, "substring/shared")
    start, end = _range(text, start, end, "substring/shared")
    return s if start == 0 and end == len(text) else MutableString(text[start:end])


def xsubstring(s, first, last=None, start=0, end=None):
    text = _bounded(s, start, end)
    if last is None:
        last = first + len(text)
    return shared.string_replicate(MutableString(text), first, last)


def string_xcopy_bang(target, at, s, first, last=None, start=0, end=None):
    return string_copy_bang(target, at, xsubstring(s, first, last, start, end))


def string_append_shared(*strings):
    if len(strings) == 1:
        string_text(strings[0], "string-append/shared")
        return strings[0]
    return string_append(*strings)
string_concatenate_shared = shared.string_concatenate
string_concatenate_reverse_shared = shared.string_concatenate_reverse


def _case(text, proc):
    return "".join(proc(Character(c)).value for c in text)


def string_upcase(s, start=0, end=None):
    return MutableString(_case(_bounded(s, start, end), char_upcase))


def string_downcase(s, start=0, end=None):
    return MutableString(_case(_bounded(s, start, end), char_downcase))


def string_upcase_bang(s, start=0, end=None):
    return _overwrite(s, start, end, lambda text: _case(text, char_upcase))


def string_downcase_bang(s, start=0, end=None):
    return _overwrite(s, start, end, lambda text: _case(text, char_downcase))


def _titlecase(text):
    result = []
    in_word = False
    for c in text:
        if c.isalpha():
            mapped = c.lower() if in_word else c.title()
            result.append(mapped if len(mapped) == 1 else c)
            in_word = True
        else:
            result.append(c)
            in_word = False
    return "".join(result)


def string_titlecase(s, start=0, end=None):
    return MutableString(_titlecase(_bounded(s, start, end)))


def string_titlecase_bang(s, start=0, end=None):
    return _overwrite(s, start, end, _titlecase)

def string_tokenize(s, token_set=GRAPHIC, start=0, end=None):
    if not char_set_q(token_set):
        raise TypeError("string-tokenize expected a character set")
    text = _bounded(s, start, end)
    tokens = []
    first = None
    for i, c in enumerate(text):
        if char_set_contains_q(token_set, Character(c)):
            if first is None:
                first = i
        elif first is not None:
            tokens.append(MutableString(text[first:i]))
            first = None
    if first is not None:
        tokens.append(MutableString(text[first:]))
    return py_to_list(tokens)


def make_kmp_restart_vector(pat, equal=char_eq_q, start=0, end=None):
    chars = list(map(Character, _bounded(pat, start, end)))
    rv = [-1] * len(chars)
    j = -1
    for i in range(1, len(chars)):
        while j >= 0 and equal(chars[i - 1], chars[j]) is False:
            j = rv[j]
        j += 1
        rv[i] = rv[j] if equal(chars[i], chars[j]) is not False else j
    return rv


def kmp_step(pat, rv, c, i, equal, p_start):
    text = string_text(pat, "kmp-step")
    _range(text, p_start, p_start + len(rv), "kmp-step")
    if type(i) is not int or not 0 <= i < len(rv):
        raise ValueError("invalid KMP search state")
    while i >= 0:
        if equal(c, Character(text[p_start + i])) is not False:
            return i + 1
        i = rv[i]
    return 0


def string_kmp_partial_search(pat, rv, s, i, equal=char_eq_q,
                              p_start=0, s_start=0, s_end=None):
    text = string_text(s, "string-kmp-partial-search")
    s_start, s_end = _range(text, s_start, s_end, "string-kmp-partial-search")
    if type(i) is not int or not 0 <= i < len(rv):
        raise ValueError("invalid KMP search state")
    for pos in range(s_start, s_end):
        i = kmp_step(pat, rv, Character(text[pos]), i, equal, p_start)
        if i == len(rv):
            return -(pos + 1)
    return i


def comparison_result(s1, s2, *bounds):
    return values(*_compare(s1, s2, *bounds))


def comparison_result_ci(s1, s2, *bounds):
    return values(*_compare(s1, s2, *bounds, insensitive=True))
