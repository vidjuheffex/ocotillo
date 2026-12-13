"""SRFI 124 ephemerons with native key-owned conditional associations.

An externally reachable ephemeron holds neither its native key nor datum
strongly. The key carries the datum, so ordinary CPython cyclic GC can
reclaim a key/datum cycle even when the ephemeron survives. A dead
ephemeron's weak-reference callback normally detaches its association
from a surviving key. A datum which itself retains that ephemeron can
delay detachment; SRFI 124 does not require every eligible break.

Keys without private key-owned storage use the permitted conservative
strong fallback. A weak reference to an RPair wrapper is not a proxy
for its Scheme logical location.
"""
from threading import RLock
from weakref import ref

from ocotillo.runtime.ephemeron_keys import EphemeronKey


_SLOT = EphemeronKey.__dict__["_Z_ephemeron_entries"]
_LOCK = RLock()
_MISSING = object()


def _entries(key):
    try:
        return _SLOT.__get__(key, type(key))
    except AttributeError:
        return None


def _forget(dead, key_ref):
    key = key_ref()
    if key is None:
        return
    with _LOCK:
        entries = _entries(key)
        if entries is None:
            return
        removed = entries.pop(dead, _MISSING)
        if not entries:
            _SLOT.__delete__(key)
    # Do not execute an arbitrary datum finalizer under the lock.
    del removed


class Ephemeron(EphemeronKey):
    """Disjoint immutable key/datum association; GC may break it."""

    __slots__ = ("_key_ref", "_entry_ref", "_strong")

    def __init__(self, key, datum):
        self._key_ref = self._entry_ref = None
        self._strong = None
        if not isinstance(key, EphemeronKey):
            self._strong = (key, datum)
            return

        key_ref = ref(key)

        def forget(dead):
            _forget(dead, key_ref)

        entry_ref = ref(self, forget)
        self._key_ref, self._entry_ref = key_ref, entry_ref
        with _LOCK:
            entries = _entries(key)
            if entries is None:
                entries = {}
                _SLOT.__set__(key, entries)
            entries[entry_ref] = datum

    def __repr__(self):
        return "#<ephemeron>"


def make_ephemeron(key, datum):
    return Ephemeron(key, datum)


def ephemeron_q(value):
    return isinstance(value, Ephemeron)


def _require(value):
    if not ephemeron_q(value):
        raise TypeError("expected an ephemeron")
    return value


def ephemeron_broken_q(value):
    value = _require(value)
    return value._key_ref is not None and value._key_ref() is None


def ephemeron_key(value):
    value = _require(value)
    if value._key_ref is None:
        return value._strong[0]
    key = value._key_ref()
    return False if key is None else key


def ephemeron_datum(value):
    value = _require(value)
    if value._key_ref is None:
        return value._strong[1]
    # Hold the owner alive while retrieving its datum.
    key = value._key_ref()
    if key is None:
        return False
    with _LOCK:
        return _entries(key)[value._entry_ref]


def reference_barrier(key):
    """The Python argument stays strongly reachable until this call returns."""
    return True
