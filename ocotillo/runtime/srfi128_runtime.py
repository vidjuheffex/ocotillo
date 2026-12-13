"""Stack-safe structural hashing for the bundled SRFI 128 comparator.

The ordinary acyclic result is exactly the reference implementation's pair
and vector fold. Equal cyclic pair/vector graphs can have different numbers
of nodes and sharing patterns, so cyclic structural keys share one hash.
Other types retain the Scheme default-hash dispatch.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from ocotillo.runtime.pairs import Pair

_END = object()


def _children(obj):
    if isinstance(obj, Pair):
        return iter((obj.car, obj.cdr))
    if isinstance(obj, list):
        return iter(obj)
    return None


@dataclass(slots=True)
class _Frame:
    key: int
    children: Iterator
    result: int


def structural_hash(obj, atom, salt, bound):
    """Fold built-in pairs/vectors without recursive Python/Scheme calls."""
    children = _children(obj)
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
            children = _children(child)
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


__all__ = ["structural_hash"]
