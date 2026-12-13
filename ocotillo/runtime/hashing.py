"""Shared hash primitives for SRFI 69, SRFI 128 and hash-table storage.

Equality policies differ: SRFI 128's default comparator dispatches registered
types and uses numerical equality, while SRFI 69's generic hash must be
compatible with the runtime's equal?. Share the structural traversal and
builtin hash primitives without silently substituting one equality policy
for another.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import secrets
import sys
from typing import Iterator

from ocotillo.runtime.base_runtime import number_q
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character, Text, string_q, string_text

HASH_BOUND = 1 << 25
# Stable within a process, not shared between independent interpreter runs.
HASH_SALT = secrets.randbelow(sys.maxsize)
_MASK64 = (1 << 64) - 1
_END = object()


def initial_hash_salt():
    return HASH_SALT


def _mix(code, salt):
    """Avalanche all bits of a native hash (SplitMix64 finalizer).

    Native numeric hashes preserve equality across Python's numeric types,
    but many fractions have correlated low bits. Mix them before using
    them in dictionary buckets. This is not a cryptographic hash.
    """
    code = (code + salt) & _MASK64
    code = ((code ^ (code >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    code = ((code ^ (code >> 27)) * 0x94D049BB133111EB) & _MASK64
    return (code ^ (code >> 31)) & sys.maxsize


def number_hash(obj, salt=HASH_SALT):
    """Hash the full numeric value, with equal numbers hashing alike."""
    if not number_q(obj):
        raise TypeError("number-hash requires a number")
    # Use a stable code for NaNs, including complex numbers with a NaN
    # component. Do not convert large exact numbers to floats.
    if ((isinstance(obj, float) and math.isnan(obj))
            or (isinstance(obj, complex)
                and (math.isnan(obj.real) or math.isnan(obj.imag)))):
        return _mix(0x7FF8000000000000, salt)
    return _mix(hash(obj), salt)


def text_hash(obj, salt=HASH_SALT):
    """Hash the text, not its Python object identity or printed spelling."""
    return _mix(hash(string_text(obj, "string-hash")), salt)


def _equal_atom_hash(obj):
    """Leaf policy for the runtime's equal? relation.

    Unknown host objects may have arbitrary structural equality and may
    be unhashable. Their type is the only generally safe discriminator.
    In particular, a repr can include an address or insertion order even
    when two objects compare equal.
    """
    kind = type(obj)
    if kind is bool:
        return HASH_SALT if obj else 0
    if kind is tuple and not obj:
        return 0
    if kind is Symbol:
        return text_hash(obj.name)
    if kind is Character:
        return text_hash(obj.value)
    if string_q(obj):
        return text_hash(obj)
    if number_q(obj):
        return number_hash(obj)
    if kind in (bytes, bytearray):
        return _mix(hash(bytes(obj)), HASH_SALT)
    if kind is Text:
        return text_hash(obj.value)
    return _mix(id(kind), HASH_SALT)


def equal_hash(obj, bound=None):
    """The generic SRFI 69 hash, compatible with equal?."""
    result = structural_hash(obj, _equal_atom_hash, HASH_SALT, HASH_BOUND,
                             native_only=True)
    return result % (sys.maxsize if bound is None else bound)


def _children(obj, native_only):
    # equal? compares native pairs/vectors structurally. Foreign subclasses
    # can define their own equality, so its leaf policy handles those.
    if (type(obj) is Pair if native_only else isinstance(obj, Pair)):
        return iter((obj.car, obj.cdr))
    if (type(obj) is list if native_only else isinstance(obj, list)):
        return iter(obj)
    return None


@dataclass(slots=True)
class _Frame:
    key: int
    children: Iterator
    result: int


def structural_hash(obj, atom, salt, bound, *, native_only=False):
    """Fold pairs/vectors iteratively, independently of their sharing.

    All graphs containing a pair/vector cycle use the same hash: equal?
    can identify cyclic graphs with different cycle lengths. An atom's
    equality policy is supplied by its caller.
    """
    children = _children(obj, native_only)
    if children is None:
        return atom(obj)

    frames = [_Frame(id(obj), children, salt)]
    active = {id(obj)}
    complete = {}

    while frames:
        frame = frames[-1]
        child = next(frame.children, _END)
        if child is _END:
            result = frame.result
            complete[frame.key] = result
            active.remove(frame.key)
            frames.pop()
            if not frames:
                return result
            frame = frames[-1]
        else:
            key = id(child)
            children = _children(child, native_only)
            if children is None:
                result = atom(child)
            elif key in active:
                # Independent of the graph's representation or sharing.
                return 0
            elif key in complete:
                result = complete[key]
            else:
                active.add(key)
                frames.append(_Frame(key, children, salt))
                continue
        frame.result = (frame.result * 33) % bound + result


__all__ = [
    "initial_hash_salt", "number_hash", "text_hash", "equal_hash",
    "structural_hash",
]
