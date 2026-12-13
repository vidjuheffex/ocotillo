"""Dictionary-backed storage and operations for (srfi 125).

The existing SRFI 69 representation is intentionally unchanged. SRFI 125
tables carry a type predicate, cached key hashes, and an immutability flag.
Callbacks use Scheme truth (only False is false). A callback cannot mutate
the table whose associations or key predicates are being traversed.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass

from ocotillo.runtime.base_runtime import eq_q, eqv_q, number_q
from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.pairs import cons, py_to_list
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character

_MISSING = object()
_UNSUPPORTED_OPTIONS = {
    "thread-safe", "weak-keys", "weak-values", "ephemeral-keys", "ephemeral-values"
}


def _eq_hash(key):
    # Match Ocotillo's actual eq? semantics, not Python identity alone.
    if type(key) in (int, str, Character):
        return hash(key)
    return id(key)


def _eqv_hash(key):
    if number_q(key):
        return hash(key)
    return _eq_hash(key)


@dataclass(frozen=True, slots=True, eq=False)
class _Key:
    table: HashTable
    key: object
    code: int

    def __hash__(self):
        return self.code

    def __eq__(self, other):
        return (type(other) is _Key and self.table is other.table
                and self.table.equal(self.key, other.key) is not False)


class HashTable:
    __slots__ = ("type_test", "equal", "hash_function", "mutable", "_entries", "_reading")

    def __init__(self, type_test, equal, hash_function):
        self.type_test = type_test
        self.equal = equal
        self.hash_function = hash_function
        self.mutable = True
        self._entries = {}
        self._reading = 0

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

    def key(self, key):
        if self.type_test(key) is False:
            raise TypeError("key rejected by hash table comparator")
        # These precise predicates may use implementation-owned hashing.
        # Unlike structural default-hash this remains stable for mutable
        # identity keys and can hash cyclic data without recursion.
        if self.equal is eq_q:
            code = _eq_hash(key)
        elif self.equal is eqv_q:
            code = _eqv_hash(key)
        else:
            code = self.hash_function(key)
            if type(code) is not int or code < 0:
                raise ValueError("hash function must return a nonnegative exact integer")
        return _Key(self, key, code)

    def __repr__(self):
        return f"<srfi125 hash-table size={len(self._entries)} mutable={self.mutable}>"


def make_table(type_test, equal, hash_function, *options):
    """Allocate a mutable table; capacity hints do not affect Python dicts."""
    if any(not callable(proc) for proc in (type_test, equal, hash_function)):
        raise TypeError("make-hash-table requires a type predicate, equality and hash procedure")
    for option in options:
        if isinstance(option, Symbol) and option.name in _UNSUPPORTED_OPTIONS:
            raise ValueError(f"unsupported hash table option: {option.name}")
        if callable(option):
            raise TypeError("hash table options cannot be procedures")
        # Other implementation-dependent hints, including capacity, are ignored.
    return HashTable(type_test, equal, hash_function)


def hash_table_q(obj):
    return isinstance(obj, HashTable)


def _table(table):
    if not hash_table_q(table):
        raise TypeError("expected an SRFI 125 hash table")
    return table


def _mutable(table):
    table = _table(table)
    table.require_mutable()
    return table


def freeze(table):
    _mutable(table).mutable = False
    return table


def hash_table_mutable_q(table):
    return _table(table).mutable


def hash_table_equivalence_function(table):
    return _table(table).equal


def hash_table_hash_function(table):
    table = _table(table)
    # An identity-aware implementation hash is not a public Scheme hash.
    return False if table.equal in (eq_q, eqv_q) else table.hash_function


def _lookup(table, key):
    with table.reading():
        return table._entries.get(table.key(key), _MISSING)


def _put(table, key, value, *, unique=False):
    with table.reading():
        wrapped = table.key(key)
        if unique and wrapped in table._entries:
            raise ValueError("duplicate hash-table constructor key")
        # Python dict normally retains the original equal key. SRFI 125 set!
        # replaces the association, so replace its representative too.
        table._entries.pop(wrapped, None)
        table._entries[wrapped] = value


def _pairs(items):
    if len(items) % 2:
        raise ValueError("hash-table requires alternating keys and values")
    return zip(items[::2], items[1::2])


def initialize_unique(table, *items):
    table = _mutable(table)
    for key, value in _pairs(items):
        _put(table, key, value, unique=True)
    return freeze(table)


def hash_table_contains_q(table, key):
    return _lookup(_table(table), key) is not _MISSING


def hash_table_empty_q(table):
    return not _table(table)._entries


def hash_table_ref(table, key, failure=_MISSING, success=_MISSING):
    value = _lookup(_table(table), key)
    if value is _MISSING:
        if failure is _MISSING:
            raise KeyError(key)
        return failure()
    return value if success is _MISSING else success(value)


def hash_table_ref_default(table, key, default):
    value = _lookup(_table(table), key)
    return default if value is _MISSING else value


def hash_table_set_bang(table, *items):
    table = _mutable(table)
    for key, value in _pairs(items):
        _put(table, key, value)


def hash_table_delete_bang(table, *keys):
    table = _mutable(table)
    count = 0
    for key in keys:
        with table.reading():
            count += table._entries.pop(table.key(key), _MISSING) is not _MISSING
    return count


def hash_table_intern_bang(table, key, failure):
    table = _table(table)
    value = _lookup(table, key)
    if value is _MISSING:
        table.require_mutable()
        value = failure()
        _put(table, key, value)
    return value


def hash_table_update_bang(table, key, updater, failure=_MISSING, success=_MISSING):
    table = _mutable(table)
    value = hash_table_ref(table, key, failure, success)
    _put(table, key, updater(value))


def hash_table_update_bang_default(table, key, updater, default):
    table = _mutable(table)
    _put(table, key, updater(hash_table_ref_default(table, key, default)))


def hash_table_pop_bang(table):
    table = _mutable(table)
    key, value = table._entries.popitem()
    return values(key.key, value)


def hash_table_clear_bang(table):
    _mutable(table)._entries.clear()


def hash_table_size(table):
    return len(_table(table)._entries)


def hash_table_keys(table):
    return py_to_list(key.key for key in _table(table)._entries)


def hash_table_values(table):
    return py_to_list(_table(table)._entries.values())


def hash_table_entries(table):
    table = _table(table)
    return values(hash_table_keys(table), hash_table_values(table))


def hash_table_find(proc, table, failure):
    table = _table(table)
    with table.reading():
        for key, value in table._entries.items():
            result = proc(key.key, value)
            if result is not False:
                return result
    return failure()


def hash_table_count(pred, table):
    table = _table(table)
    with table.reading():
        return sum(pred(key.key, value) is not False
                   for key, value in table._entries.items())


def map_to(proc, result, table):
    table = _table(table)
    result = _mutable(result)
    with table.reading():
        for key, value in table._entries.items():
            _put(result, key.key, proc(value))
    return result


def hash_table_for_each(proc, table):
    table = _table(table)
    with table.reading():
        for key, value in table._entries.items():
            proc(key.key, value)


def hash_table_walk(table, proc):
    return hash_table_for_each(proc, table)


def hash_table_map_bang(proc, table):
    table = _mutable(table)
    with table.reading():
        for key, value in table._entries.items():
            table._entries[key] = proc(key.key, value)


def hash_table_map_to_list(proc, table):
    table = _table(table)
    with table.reading():
        return py_to_list(proc(key.key, value)
                          for key, value in table._entries.items())


def hash_table_fold(proc, seed, table):
    # Accept the deprecated SRFI 69 order, too.
    if hash_table_q(proc):
        proc, seed, table = seed, table, proc
    table = _table(table)
    with table.reading():
        for key, value in table._entries.items():
            seed = proc(key.key, value, seed)
    return seed


def hash_table_prune_bang(proc, table):
    table = _mutable(table)
    with table.reading():
        remove = [key for key, value in table._entries.items()
                  if proc(key.key, value) is not False]
        for key in remove:
            del table._entries[key]


def hash_table_empty_copy(table):
    table = _table(table)
    return HashTable(table.type_test, table.equal, table.hash_function)


def hash_table_copy(table, mutable=False):
    table = _table(table)
    result = hash_table_empty_copy(table)
    # The same keys retain the same validated hashes in a fresh dictionary.
    # Guard both tables against writes from equality callbacks.
    with table.reading(), result.reading():
        result._entries = {_Key(result, key.key, key.code): value
                           for key, value in table._entries.items()}
    result.mutable = mutable is not False
    return result


def hash_table_to_alist(table):
    return py_to_list(cons(key.key, value) for key, value in _table(table)._entries.items())


def _compatible(first, second):
    first, second = _table(first), _table(second)
    # Separate comparator records are fine when their equality procedure is
    # the same; comparisons across distinct predicates are outside SRFI 125.
    if first.equal is not second.equal:
        raise ValueError("hash tables use different equality predicates")
    return first, second


def table_equal(equal, first, second):
    first, second = _compatible(first, second)
    if len(first._entries) != len(second._entries):
        return False
    with first.reading(), second.reading():
        for key, value in first._entries.items():
            other = _lookup(second, key.key)
            if other is _MISSING or equal(value, other) is False:
                return False
    return True


def hash_table_union_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is not second:
        with second.reading(), first.reading():
            for key, value in second._entries.items():
                wrapped = first.key(key.key)
                if wrapped not in first._entries:
                    first._entries[wrapped] = value
    return first


def hash_table_intersection_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is not second:
        with first.reading(), second.reading():
            remove = [key for key in first._entries if _lookup(second, key.key) is _MISSING]
            for key in remove:
                del first._entries[key]
    return first


def hash_table_difference_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is second:
        first._entries.clear()
    else:
        with first.reading(), second.reading():
            remove = [key for key in first._entries if _lookup(second, key.key) is not _MISSING]
            for key in remove:
                del first._entries[key]
    return first


def hash_table_xor_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is second:
        first._entries.clear()
    else:
        with first.reading(), second.reading():
            # Toggle only original associations of the second table.
            for key, value in second._entries.items():
                wrapped = first.key(key.key)
                if wrapped in first._entries:
                    del first._entries[wrapped]
                else:
                    first._entries[wrapped] = value
    return first


__all__ = [
    "make_table", "initialize_unique", "map_to", "table_equal",
    "hash_table_q", "hash_table_mutable_q", "hash_table_equivalence_function",
    "hash_table_hash_function", "hash_table_contains_q", "hash_table_empty_q",
    "hash_table_ref", "hash_table_ref_default", "hash_table_set_bang",
    "hash_table_delete_bang", "hash_table_intern_bang", "hash_table_update_bang",
    "hash_table_update_bang_default", "hash_table_pop_bang", "hash_table_clear_bang",
    "hash_table_size", "hash_table_keys", "hash_table_values", "hash_table_entries",
    "hash_table_find", "hash_table_count", "hash_table_for_each", "hash_table_walk",
    "hash_table_map_bang", "hash_table_map_to_list", "hash_table_fold",
    "hash_table_prune_bang", "hash_table_empty_copy", "hash_table_copy",
    "hash_table_to_alist", "hash_table_union_bang", "hash_table_intersection_bang",
    "hash_table_difference_bang", "hash_table_xor_bang",
]
