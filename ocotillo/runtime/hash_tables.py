"""Shared dictionary-backed association storage for the Scheme hash-table APIs.

Constructors choose the equality, hash and domain policies. Operations
choose API-specific replacement, copy, merge and traversal semantics.
Both public interfaces recognize this representation, including immutable
tables; neither can bypass the other constructor's key policy.
"""

from __future__ import annotations

from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
import sys

from ocotillo.runtime.base_runtime import eq_q, eqv_q, number_q
from ocotillo.runtime.hashing import number_hash
from ocotillo.runtime.random_access_lists import RPair
from ocotillo.runtime.symbols import Symbol, interned_symbol_q
from ocotillo.runtime.text import Character

MISSING = object()


def identity_hash(key, bound=None):
    """Hash consistently with Ocotillo's eq?, including immediate values."""
    if type(key) is RPair:
        origin, remaining = key.location
        code = hash((id(origin), remaining)) % sys.maxsize
    else:
        code = number_hash(key) if type(key) is int else (
            hash(key) % sys.maxsize if type(key) in (str, Character) else id(key)
        )
    return code if bound is None else code % bound


def eqv_hash(key, bound=None):
    code = number_hash(key) if number_q(key) else identity_hash(key)
    return code if bound is None else code % bound


@dataclass(slots=True, eq=False)
class _Key:
    table: HashTableStorage
    key: object
    code: int

    def __hash__(self):
        return self.code

    def __eq__(self, other):
        if type(other) is not _Key or self.table is not other.table:
            return False
        return self.table.equivalence_function(self.key, other.key) is not False


def _original(wrapped):
    return wrapped.key if type(wrapped) is _Key else wrapped


class HashTableStorage:
    """One storage representation, independent of public API argument order."""

    __slots__ = (
        "equivalence_function", "hash_function", "type_test", "plain_symbols",
        "legacy", "mutable", "_entries", "_reading", "_identity_hash",
    )

    def __init__(
        self, equivalence_function, hash_function, *,
        type_test=None, plain_symbols=False, legacy=False,
    ):
        self.equivalence_function = equivalence_function
        self.hash_function = hash_function
        self.type_test = type_test
        self.plain_symbols = plain_symbols
        self.legacy = legacy
        self.mutable = True
        # Dict values retain the actual stored wrapper, not just the
        # proposed key. Updating an equal key can then preserve its
        # position while dropping the previous key representative.
        self._entries = {}
        self._reading = 0
        self._identity_hash = (
            None if legacy else
            identity_hash if equivalence_function is eq_q else
            eqv_hash if equivalence_function is eqv_q else None
        )

    @property
    def effective_hash_function(self):
        return self._identity_hash or self.hash_function

    @property
    def implementation_hash(self):
        return self._identity_hash is not None

    @contextmanager
    def reading(self):
        self._reading += 1
        try:
            yield
        finally:
            self._reading -= 1

    def require_mutable(self):
        if not self.mutable:
            raise TypeError("cannot mutate an immutable hash table")
        if self._reading:
            raise RuntimeError("cannot mutate a hash table from its traversal or key callback")

    def freeze(self):
        self.require_mutable()
        self.mutable = False
        return self

    def _wrapped(self, key):
        if self.plain_symbols and interned_symbol_q(key):
            # Only the legacy constructor's proven builtin predicates
            # select this shortcut. Wrapped nonsymbol keys cannot equal it.
            return key
        if self.legacy:
            return _Key(self, key, int(self.hash_function(key)))
        if self.type_test is not None and self.type_test(key) is False:
            raise TypeError("key rejected by hash table comparator")
        code = self.effective_hash_function(key)
        if type(code) is not int or code < 0:
            raise ValueError("hash function must return a nonnegative exact integer")
        return _Key(self, key, code)

    def __repr__(self):
        return f"<hash-table size={self.size()} mutable={self.mutable}>"

    def size(self):
        return len(self._entries)

    def associations(self):
        """Iterate live associations; callers choose snapshot or guarded traversal."""
        return ((_original(key), value) for key, value in self._entries.values())

    def lookup(self, key):
        # Keep the mutation guard around both hash and equality callbacks.
        self._reading += 1
        try:
            entry = self._entries.get(self._wrapped(key), MISSING)
        finally:
            self._reading -= 1
        return MISSING if entry is MISSING else entry[1]

    def contains(self, key):
        with self.reading():
            return self._wrapped(key) in self._entries

    def put(self, key, value, *, replace=False, unique=False, keep=False):
        self.require_mutable()
        with self.reading():
            wrapped = self._wrapped(key)
            if self.plain_symbols and type(wrapped) is Symbol and not (replace or unique or keep):
                self._entries[wrapped] = (wrapped, value)
                return
            entry = self._entries.get(wrapped, MISSING)
            if entry is not MISSING:
                if unique:
                    raise ValueError("duplicate hash-table constructor key")
                if keep:
                    return
                if replace:
                    # SRFI 125 deletes the previous association.
                    del self._entries[wrapped]
                else:
                    # Preserve the legacy insertion position but stop
                    # retaining the previous representative. Equivalent
                    # keys must have the same hash by contract.
                    stored = entry[0]
                    if type(stored) is _Key:
                        stored.key = key
                    wrapped = stored
            self._entries[wrapped] = (wrapped, value)

    def delete(self, key):
        self.require_mutable()
        with self.reading():
            return self._entries.pop(self._wrapped(key), MISSING) is not MISSING

    def pop(self):
        self.require_mutable()
        _, (key, value) = self._entries.popitem()
        return _original(key), value

    def clear(self):
        self.require_mutable()
        self._entries.clear()

    def empty_copy(self):
        result = copy(self)
        result._entries = {}
        result._reading = 0
        result.mutable = True
        return result

    def copy(self, mutable=True):
        result = self.empty_copy()
        with self.reading(), result.reading():
            for key, value in self._entries.values():
                wrapped = _Key(result, key.key, key.code) if type(key) is _Key else key
                result._entries[wrapped] = (wrapped, value)
        result.mutable = mutable
        return result

    def map_values(self, proc):
        self.require_mutable()
        with self.reading():
            for wrapped, (key, value) in self._entries.items():
                self._entries[wrapped] = (key, proc(_original(key), value))

    def prune(self, predicate):
        self.require_mutable()
        with self.reading():
            remove = [
                wrapped for wrapped, (key, value) in self._entries.items()
                if predicate(_original(key), value) is not False
            ]
            for wrapped in remove:
                del self._entries[wrapped]


def hash_table_q(obj):
    return isinstance(obj, HashTableStorage)
