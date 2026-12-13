"""Scalar cursor and terminal helpers for the portable show libraries."""
import re
import unicodedata

from ocotillo.runtime.text import Character, MutableString, char_q, string_text

_SGR = re.compile(r"\x1b\[[0-9;:]*m")
_BIDI = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def cursor_index(text, pred, start=0, end=None):
    text = string_text(text, "string-index")
    end = len(text) if end is None else end
    for i in range(start, end):
        c = Character(text[i])
        if (c == pred if char_q(pred) else pred(c) is not False):
            return i
    return end


def cursor_index_right(text, pred, start=0, end=None):
    text = string_text(text, "string-index-right")
    end = len(text) if end is None else end
    for i in range(end-1, start-1, -1):
        c = Character(text[i])
        if (c == pred if char_q(pred) else pred(c) is not False):
            return i + 1
    return start


def clamped_substring(text, lo, hi):
    text = string_text(text, "substring/width")
    return MutableString(text[max(0, lo):max(0, hi)])


def char_width(ch, wide=False):
    if unicodedata.category(ch) in ("Mn", "Cf"):
        return 0
    east = unicodedata.east_asian_width(ch)
    return 2 if east in ("W", "F") or (wide and east == "A") else 1


def _tokens(text):
    i = 0
    while i < len(text):
        esc = _SGR.match(text, i)
        if esc:
            yield esc.group(), True
            i = esc.end()
        else:
            yield text[i], False
            i += 1


def terminal_width(text, start=0, end=None, *, wide=False):
    text = string_text(text, "string-terminal-width")
    return sum(0 if esc else char_width(ch, wide)
               for ch, esc in _tokens(text[start:end]))


def terminal_width_wide(text, start=0, end=None):
    return terminal_width(text, start, end, wide=True)


def terminal_substring(text, lo, hi, *, wide=False):
    text = string_text(text, "substring-terminal-width")
    selected = []
    pos = 0
    for ch, esc in _tokens(text):
        nxt = pos + (0 if esc else char_width(ch, wide))
        if nxt > hi:
            break
        if nxt > lo or (nxt == pos and lo < pos <= hi) or (lo < 0 and pos == 0):
            selected.append(ch)
        pos = nxt
    return MutableString("".join(selected))


def terminal_substring_wide(text, lo, hi):
    return terminal_substring(text, lo, hi, wide=True)


def terminal_preserve(text):
    text = string_text(text, "substring-terminal-preserve")
    return MutableString("".join(ch for ch, esc in _tokens(text)
                                 if esc or ch in _BIDI))


def transform_text(text, upper):
    text = string_text(text, "case formatter")
    # Apply casing to maximal text runs, not individual code points
    # (context-sensitive mappings such as Greek final sigma matter).
    case = str.upper if upper is not False else str.lower
    pieces = []
    end = 0
    for m in _SGR.finditer(text):
        pieces.extend((case(text[end:m.start()]), m.group()))
        end = m.end()
    pieces.append(case(text[end:]))
    return MutableString("".join(pieces))
