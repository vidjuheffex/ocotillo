"""SRFI 125 operations over shared hash-table storage."""

from __future__ import annotations

from ocotillo.runtime.hash_tables import (
    HashTableStorage, MISSING as _MISSING, hash_table_q,
)
from ocotillo.runtime.control_runtime import values
from ocotillo.runtime.pairs import cons, py_to_list
from ocotillo.runtime.symbols import Symbol
_UNSUPPORTED_OPTIONS = {
    "thread-safe", "weak-keys", "weak-values", "ephemeral-keys", "ephemeral-values"
}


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
    return HashTableStorage(equal, hash_function, type_test=type_test)


def _table(table):
    if not hash_table_q(table):
        raise TypeError("expected a Scheme hash table")
    return table


def _mutable(table):
    table = _table(table)
    table.require_mutable()
    return table


def freeze(table):
    return _table(table).freeze()


def hash_table_mutable_q(table):
    return _table(table).mutable


def hash_table_equivalence_function(table):
    return _table(table).equivalence_function


def hash_table_hash_function(table):
    table = _table(table)
    # An identity-aware implementation hash is not a public Scheme hash.
    return False if table.implementation_hash else table.effective_hash_function


def _pairs(items):
    if len(items) % 2:
        raise ValueError("hash-table requires alternating keys and values")
    return zip(items[::2], items[1::2])


def initialize_unique(table, *items):
    table = _mutable(table)
    for key, value in _pairs(items):
        table.put(key, value, unique=True)
    return freeze(table)


def hash_table_contains_q(table, key):
    return _table(table).contains(key)


def hash_table_empty_q(table):
    return _table(table).size() == 0


def hash_table_ref(table, key, failure=_MISSING, success=_MISSING):
    value = _table(table).lookup(key)
    if value is _MISSING:
        if failure is _MISSING:
            raise KeyError(key)
        return failure()
    return value if success is _MISSING else success(value)


def hash_table_ref_default(table, key, default):
    value = _table(table).lookup(key)
    return default if value is _MISSING else value


def hash_table_set_bang(table, *items):
    table = _mutable(table)
    for key, value in _pairs(items):
        table.put(key, value, replace=True)


def hash_table_delete_bang(table, *keys):
    table = _mutable(table)
    count = 0
    for key in keys:
        count += table.delete(key)
    return count


def hash_table_intern_bang(table, key, failure):
    table = _table(table)
    value = table.lookup(key)
    if value is _MISSING:
        table.require_mutable()
        value = failure()
        table.put(key, value, replace=True)
    return value


def hash_table_update_bang(table, key, updater, failure=_MISSING, success=_MISSING):
    table = _mutable(table)
    value = hash_table_ref(table, key, failure, success)
    table.put(key, updater(value), replace=True)


def hash_table_update_bang_default(table, key, updater, default):
    table = _mutable(table)
    table.put(key, updater(hash_table_ref_default(table, key, default)), replace=True)


def hash_table_pop_bang(table):
    table = _mutable(table)
    return values(*table.pop())


def hash_table_clear_bang(table):
    _table(table).clear()


def hash_table_size(table):
    return _table(table).size()


def hash_table_keys(table):
    return py_to_list(key for key, _ in _table(table).associations())


def hash_table_values(table):
    return py_to_list(value for _, value in _table(table).associations())


def hash_table_entries(table):
    table = _table(table)
    return values(hash_table_keys(table), hash_table_values(table))


def hash_table_find(proc, table, failure):
    table = _table(table)
    with table.reading():
        for key, value in table.associations():
            result = proc(key, value)
            if result is not False:
                return result
    return failure()


def hash_table_count(pred, table):
    table = _table(table)
    with table.reading():
        return sum(pred(key, value) is not False
                   for key, value in table.associations())


def map_to(proc, result, table):
    table = _table(table)
    result = _mutable(result)
    with table.reading():
        for key, value in table.associations():
            result.put(key, proc(value), replace=True)
    return result


def hash_table_for_each(proc, table):
    table = _table(table)
    with table.reading():
        for key, value in table.associations():
            proc(key, value)


def hash_table_walk(table, proc):
    return hash_table_for_each(proc, table)


def hash_table_map_bang(proc, table):
    table = _mutable(table)
    table.map_values(proc)


def hash_table_map_to_list(proc, table):
    table = _table(table)
    with table.reading():
        return py_to_list(proc(key, value)
                          for key, value in table.associations())


def hash_table_fold(proc, seed, table):
    # Accept the deprecated SRFI 69 order, too.
    if hash_table_q(proc):
        proc, seed, table = seed, table, proc
    table = _table(table)
    with table.reading():
        for key, value in table.associations():
            seed = proc(key, value, seed)
    return seed


def hash_table_prune_bang(proc, table):
    table = _mutable(table)
    table.prune(proc)


def hash_table_empty_copy(table):
    return _table(table).empty_copy()


def hash_table_copy(table, mutable=False):
    return _table(table).copy(mutable=mutable is not False)


def hash_table_to_alist(table):
    return py_to_list(cons(key, value) for key, value in _table(table).associations())


def _compatible(first, second):
    first, second = _table(first), _table(second)
    # Separate comparator records are fine when their equality procedure is
    # the same; comparisons across distinct predicates are outside SRFI 125.
    if first.equivalence_function is not second.equivalence_function:
        raise ValueError("hash tables use different equality predicates")
    return first, second


def table_equal(equal, first, second):
    first, second = _compatible(first, second)
    if first.size() != second.size():
        return False
    with first.reading(), second.reading():
        for key, value in first.associations():
            other = second.lookup(key)
            if other is _MISSING or equal(value, other) is False:
                return False
    return True


def hash_table_union_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is not second:
        with second.reading():
            for key, value in second.associations():
                first.put(key, value, keep=True)
    return first


def hash_table_intersection_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is not second:
        with second.reading():
            first.prune(lambda key, value: not second.contains(key))
    return first


def hash_table_difference_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is second:
        first.clear()
    else:
        with second.reading():
            first.prune(lambda key, value: second.contains(key))
    return first


def hash_table_xor_bang(first, second):
    first, second = _compatible(first, second)
    first.require_mutable()
    if first is second:
        first.clear()
    else:
        with second.reading():
            for key, value in second.associations():
                if not first.delete(key):
                    first.put(key, value)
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
