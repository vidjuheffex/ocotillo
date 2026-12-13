"""Native disjoint immutable pairs for SRFI 116."""

from dataclasses import dataclass

from ocotillo.runtime.ephemeron_keys import EphemeronKey
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list


@dataclass(frozen=True, slots=True, eq=False)
class IPair(EphemeronKey):
    car: object
    cdr: object

    def __repr__(self):
        return "#<ipair>"


def ipair(car, cdr):
    return IPair(car, cdr)


def ipair_q(value):
    return isinstance(value, IPair)


def _require(value, name):
    if not ipair_q(value):
        raise TypeError(f"{name} requires an immutable pair")
    return value


def icar(value):
    return _require(value, "icar").car


def icdr(value):
    return _require(value, "icdr").cdr


def list_to_ilist(value):
    items, tail = list_to_py(value, require_proper=False)
    for item in reversed(items):
        tail = IPair(item, tail)
    return tail


def ilist_to_list(value):
    items = []
    while ipair_q(value):
        items.append(value.car)
        value = value.cdr
    return py_to_list(items, value)
