"""Host helpers for the SRFI 115 Scheme NFA.

Grapheme boundary rules follow UAX #29 and pinned Unicode 17.0 data.
The string is snapshotted at the public matching boundary. Code point
indices are Scheme string indices, not UTF-8 offsets.
"""
from bisect import bisect_right

from ocotillo.runtime._regexp_unicode import GCB, EMOJI, INCB, FOLD_CLASSES
from ocotillo.runtime.pairs import Pair, py_to_list
from ocotillo.runtime.srfi14_runtime import (
    CharSet, char_set_union, char_set_intersection, FULL, _from_codes,
)
from ocotillo.runtime.symbols import string_to_symbol
from ocotillo.runtime.text import Character, string_text


def snapshot(value):
    return string_text(value, "regexp")


def check_bounds(text, start, end):
    if type(start) is not int or type(end) is not int:
        raise TypeError("regexp bounds must be exact integers")
    if not 0 <= start <= end <= len(text):
        raise ValueError("regexp bounds out of range")
    return True


def validate_tree(value):
    # Reject a cyclic SRE before the recursive compiler runs. Sharing
    # is legal; active and completed nodes are distinct.
    active, done = set(), set()
    pending = [(value, False)]
    while pending:
        obj, closing = pending.pop()
        if not isinstance(obj, Pair):
            continue
        key = id(obj)
        if closing:
            active.remove(key)
            done.add(key)
        elif key in active:
            raise ValueError("cyclic SRE")
        elif key not in done:
            active.add(key)
            pending.extend(((obj, True), (obj.cdr, False), (obj.car, False)))
    return True


def ci_set(cs, ascii_only):
    if not isinstance(cs, CharSet):
        raise TypeError("expected a character set")
    additions = set()
    for group in FOLD_CLASSES:
        members = tuple(n for n in group if not ascii_only or n < 128)
        if any(bisect_right(cs.boundaries, n) & 1 for n in members):
            additions.update(members)
    return char_set_union(cs, _from_codes(additions))


def charset_sre(cs):
    if not isinstance(cs, CharSet):
        raise TypeError("expected a character set")
    return py_to_list([string_to_symbol("/"), *(
        Character(chr(n)) for lo, hi in zip(cs.boundaries[::2], cs.boundaries[1::2])
        for n in (lo, hi - 1)
    )]) if cs.boundaries else py_to_list([string_to_symbol("or")])


def _has(ranges, cp):
    return bool(bisect_right(ranges, cp) & 1)


def _property(table, cp, default="Other"):
    for name, ranges in table.items():
        if _has(ranges, cp):
            return name
    return default


def _gcb(cp):
    return _property(GCB, cp)


def _incb(cp):
    return _property(INCB, cp, "None")


def _ep(cp):
    return _has(EMOJI["Extended_Pictographic"], cp)


def grapheme_boundary(text, start, index, end):
    if index == start or index == end:
        return True
    if not start < index < end:
        return False
    left, right = ord(text[index - 1]), ord(text[index])
    a, b = _gcb(left), _gcb(right)
    # GB3 through GB5, in order.
    if a == "CR" and b == "LF":
        return False
    if a in ("Control", "CR", "LF") or b in ("Control", "CR", "LF"):
        return True
    # GB6 through GB8: Hangul syllable components.
    if a == "L" and b in ("L", "V", "LV", "LVT"):
        return False
    if a in ("LV", "V") and b in ("V", "T"):
        return False
    if a in ("LVT", "T") and b == "T":
        return False
    # GB9, GB9a, GB9b.
    if b in ("Extend", "ZWJ", "SpacingMark") or a == "Prepend":
        return False
    # GB9c: Indic consonant, linker, consonant sequences.
    if _incb(right) == "Consonant":
        j, linker = index - 1, False
        while j >= start:
            prop = _incb(ord(text[j]))
            if prop == "Linker":
                linker = True
            elif prop != "Extend":
                if prop == "Consonant" and linker:
                    return False
                break
            j -= 1
    # GB11: extended pictographic Extend* ZWJ × pictographic.
    if a == "ZWJ" and _ep(right):
        j = index - 2
        while j >= start and _gcb(ord(text[j])) == "Extend":
            j -= 1
        if j >= start and _ep(ord(text[j])):
            return False
    # GB12/13: pair regional indicators, counting from the selected start.
    if a == b == "Regional_Indicator":
        j = index - 1
        while j >= start and _gcb(ord(text[j])) == "Regional_Indicator":
            j -= 1
        if (index - 1 - j) & 1:
            return False
    return True


def unicode_control():
    # SRFI 115's Other category is the complement of L, M, N, P, S, Z.
    # Use host Unicode categories here, as in the existing SRFI 14 sets.
    import unicodedata
    from ocotillo.runtime.srfi14_runtime import _from_sorted, _codes
    return _from_sorted(n for n in _codes(FULL) if unicodedata.category(chr(n)).startswith("C"))


_FOLD_REP = {cp: group[0] for group in FOLD_CLASSES for cp in group}


def backref_end(text, captured_start, captured_end, position, limit, insensitive, ascii_only):
    """Return the end of a matching captured slice, or Scheme false."""
    if captured_start > captured_end:
        return False
    end = position + captured_end - captured_start
    if end > limit:
        return False
    if not insensitive:
        return end if text.startswith(text[captured_start:captured_end], position, limit) else False

    def folded(char):
        cp = ord(char)
        if ascii_only and cp >= 128:
            return cp
        return _FOLD_REP.get(cp, cp)

    return end if all(
        folded(a) == folded(b)
        for a, b in zip(text[captured_start:captured_end], text[position:end])
    ) else False
