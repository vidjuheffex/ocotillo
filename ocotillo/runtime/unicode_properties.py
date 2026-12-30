"""Scalar properties shared with SRFI 14 without constructing full character sets."""

from bisect import bisect_right
import unicodedata

from ocotillo.runtime._srfi14_unicode import OTHER_ALPHABETIC

# Unicode White_Space, half-open intervals. Python also counts U+001C..001F.
WHITESPACE = (
    0x9, 0xE, 0x20, 0x21, 0x85, 0x86, 0xA0, 0xA1, 0x1680, 0x1681,
    0x2000, 0x200B, 0x2028, 0x202A, 0x202F, 0x2030, 0x205F, 0x2060,
    0x3000, 0x3001,
)


def _other_alphabetic():
    version = unicodedata.unidata_version
    # All supported CPython releases have an exact matching table. For a
    # different host Unicode version use the closest available earlier table
    # (or the oldest table), excluding currently unassigned code points.
    versions = sorted(OTHER_ALPHABETIC, key=lambda v: tuple(map(int, v.split("."))))
    numeric = tuple(map(int, version.split(".")))
    table = next(
        (v for v in reversed(versions) if tuple(map(int, v.split("."))) <= numeric),
        versions[0],
    )
    return OTHER_ALPHABETIC[table]


_OTHER = _other_alphabetic()


def alphabetic(char):
    if char.isascii():
        return char.isalpha()
    # DerivedCoreProperties includes letter numbers and Other_Alphabetic.
    return (char.isalpha() or char.islower() or char.isupper()
            or unicodedata.category(char) == "Nl"
            or (bisect_right(_OTHER, ord(char)) % 2 == 1 and unicodedata.category(char) != "Cn"))


def whitespace(char):
    return bisect_right(WHITESPACE, ord(char)) % 2 == 1
