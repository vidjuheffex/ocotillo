"""Scheme text values shared by the reader, runtime, and host interfaces."""

from collections import UserString
from dataclasses import dataclass

from ocotillo.runtime.ephemeron_keys import EphemeronKey


@dataclass(frozen=True, slots=True)
class Character:
    """One immutable Unicode scalar value."""

    value: str

    def __post_init__(self):
        if (
            type(self.value) is not str
            or len(self.value) != 1
            or 0xD800 <= ord(self.value) <= 0xDFFF
        ):
            raise ValueError("expected a single Unicode scalar value")

    def __str__(self):
        return self.value


CHARACTER_NAMES = {
    "alarm": "\a",
    "backspace": "\b",
    "delete": "\x7f",
    "escape": "\x1b",
    "newline": "\n",
    "null": "\0",
    "return": "\r",
    "space": " ",
    "tab": "\t",
}


def parse_character(name, *, fold_case=False):
    """Read a single character, a named character, or a hexadecimal scalar."""
    if len(name) == 1:
        return Character(name)
    key = name.casefold() if fold_case else name
    if key in CHARACTER_NAMES:
        return Character(CHARACTER_NAMES[key])
    if key.startswith(("x", "X")) and all(
        c in "0123456789abcdefABCDEF" for c in key[1:]
    ):
        try:
            return Character(chr(int(key[1:], 16)))
        except (ValueError, OverflowError):
            pass
    raise SyntaxError(f"unknown character name: {name!r}")


class MutableString(UserString, EphemeronKey):
    """A fixed-length Scheme string with independently mutable code points."""

    __hash__ = None

    def __init__(self, text=""):
        # Both str and list support indexing by code point. Keep the original
        # string until a write needs a mutable buffer.
        self._chars = self._text = str(text)

    def __copy__(self):
        # A shared list would let one copy invalidate the other's cached text.
        return type(self)(self.data)

    @property
    def data(self):
        """Return a native Python string containing the current characters."""
        if self._text is None:
            self._text = "".join(self._chars)
        return self._text

    def __len__(self):
        return len(self._chars)

    def __fspath__(self):
        return self.data

    def character_at(self, index):
        return Character(self._chars[index])

    def replace_range(self, start, end, text):
        """Overwrite a validated range with the same number of characters."""
        if start == 0 and end == len(self._chars):
            self._chars = self._text = text
            return
        if start == end:
            return
        if isinstance(self._chars, str):
            self._chars = list(self._chars)
        if end == start + 1:
            self._chars[start] = text
        else:
            self._chars[start:end] = text
        self._text = None


def string_q(value):
    return type(value) is str or isinstance(value, MutableString)


def string_text(value, who):
    """Return native text at a Scheme string consumer or Python boundary."""
    if not string_q(value):
        raise TypeError(f"{who} expected a string, got {value!r}")
    return str(value)


def char_q(value):
    return isinstance(value, Character)


def char_text(value, who):
    if not char_q(value):
        raise TypeError(f"{who} expected a character, got {value!r}")
    return value.value


@dataclass(frozen=True, slots=True)
class Text:
    """SRFI 135 immutable text, distinct from ordinary Scheme strings."""

    value: str

    def __post_init__(self):
        if type(self.value) is not str:
            raise TypeError("Text requires a native Unicode string")
