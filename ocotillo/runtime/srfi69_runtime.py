"""SRFI 69 compatibility operations over shared hash-table storage.

Retain bound-aware hashes, mutable copies, right-biased merge and
snapshot traversal. Comparator tables are also accepted.
"""

from __future__ import annotations

import builtins
import operator
import sys
from typing import Any, Callable

from ocotillo.runtime.hash_tables import (
    HashTableStorage, MISSING as _MISSING, hash_table_q, identity_hash,
)
from ocotillo.runtime.text import MutableString, string_text
from ocotillo.runtime.pairs import Pair, car, cdr, cons, list_to_py, py_to_list


_STRUCTURAL_TYPES = (Pair, list, dict, MutableString)


def _bounded(value: int, bound: int | None) -> int:
    return value % (sys.maxsize if bound is None else bound)


def _hashable_pair(value):
    """Collect a pair chain and convert its nested keys after checking for cycles."""
    items = []
    nested_indices = []
    seen = set()
    while isinstance(value, Pair):
        cell_id = id(value)
        if cell_id in seen:
            raise ValueError("circular list")
        seen.add(cell_id)
        item = value.car
        if isinstance(item, _STRUCTURAL_TYPES):
            nested_indices.append(len(items))
        items.append(item)
        value = value.cdr

    proper = value == ()
    for index in nested_indices:
        items[index] = _structural_hashable(items[index])
    elements = tuple(items)
    if proper:
        return elements
    return ("dotted-list", elements, _structural_hashable(value))


def _structural_hashable(value):
    """Convert common Scheme/Python aggregate data to hashable structure."""
    if isinstance(value, MutableString):
        return str(value)
    if isinstance(value, Pair):
        return _hashable_pair(value)
    if isinstance(value, list):
        return tuple(_structural_hashable(item) for item in value)
    if isinstance(value, dict):
        return tuple(
            sorted(
                (_structural_hashable(key), _structural_hashable(item))
                for key, item in value.items()
            )
        )
    return value


def hash_value(obj, bound=None):
    """Generic SRFI-69 `hash` implementation."""

    try:
        value = builtins.hash(_structural_hashable(obj))
    except TypeError:
        value = builtins.hash(repr(obj))
    return _bounded(value, bound)


def string_hash(value, bound=None):
    value = string_text(value, "string-hash")
    return _bounded(builtins.hash(value), bound)


def string_ci_hash(value, bound=None):
    value = string_text(value, "string-ci-hash")
    return _bounded(builtins.hash(value.casefold()), bound)


def hash_by_identity(obj, bound=None):
    return identity_hash(obj, bound)


class HashTable(HashTableStorage):
    """Compatibility constructor for existing Python callers."""

    __slots__ = ()

    def __init__(
        self,
        equivalence_function: Callable[[Any, Any], bool] = operator.eq,
        hash_function: Callable[[Any], int] = hash_value,
        plain_symbols: bool = False,
    ):
        super().__init__(
            equivalence_function, hash_function,
            plain_symbols=plain_symbols, legacy=True,
        )


def make_hash_table(
    equivalence_function=operator.eq, hash_function=hash_value, plain_symbols=False
):
    return HashTable(equivalence_function, hash_function, plain_symbols)


def _require_hash_table(hash_table, procedure):
    if not hash_table_q(hash_table):
        raise TypeError(f"{procedure} expected a hash table")
    return hash_table


def _call_missing_thunk(thunk, procedure):
    if not callable(thunk):
        raise TypeError(f"{procedure} expected a missing-key thunk")
    return thunk()


def hash_table_equivalence_function(hash_table):
    return _require_hash_table(
        hash_table, "hash-table-equivalence-function"
    ).equivalence_function


def hash_table_hash_function(hash_table):
    return _require_hash_table(hash_table, "hash-table-hash-function").effective_hash_function


def hash_table_ref(hash_table, key, thunk=_MISSING):
    hash_table = _require_hash_table(hash_table, "hash-table-ref")
    value = hash_table.lookup(key)
    if value is not _MISSING:
        return value
    if thunk is not _MISSING:
        return _call_missing_thunk(thunk, "hash-table-ref")
    raise KeyError(key)


def hash_table_ref_default(hash_table, key, default):
    hash_table = _require_hash_table(hash_table, "hash-table-ref/default")
    value = hash_table.lookup(key)
    return default if value is _MISSING else value


def hash_table_set_bang(hash_table, key, value):
    hash_table = _require_hash_table(hash_table, "hash-table-set!")
    hash_table.put(key, value)
    return None


def hash_table_delete_bang(hash_table, key):
    hash_table = _require_hash_table(hash_table, "hash-table-delete!")
    hash_table.delete(key)
    return None


def hash_table_exists_q(hash_table, key):
    hash_table = _require_hash_table(hash_table, "hash-table-exists?")
    return hash_table.contains(key)


def hash_table_update_bang(hash_table, key, function, thunk=_MISSING):
    hash_table = _require_hash_table(hash_table, "hash-table-update!")
    hash_table.require_mutable()
    value = hash_table_ref(hash_table, key, thunk)
    hash_table_set_bang(hash_table, key, function(value))
    return None


def hash_table_update_bang_default(hash_table, key, function, default):
    return hash_table_update_bang(hash_table, key, function, lambda: default)


def hash_table_size(hash_table):
    return _require_hash_table(hash_table, "hash-table-size").size()


def hash_table_walk(hash_table, procedure):
    hash_table = _require_hash_table(hash_table, "hash-table-walk")
    for key, value in builtins.list(hash_table.associations()):
        procedure(key, value)
    return None


def hash_table_fold(hash_table, function, init_value):
    result = init_value
    for key, value in builtins.list(
        _require_hash_table(hash_table, "hash-table-fold").associations()
    ):
        result = function(key, value, result)
    return result


def hash_table_keys(hash_table):
    return py_to_list(
        key
        for key, _ in _require_hash_table(
            hash_table, "hash-table-keys"
        ).associations()
    )


def hash_table_values(hash_table):
    return py_to_list(
        value
        for _, value in _require_hash_table(
            hash_table, "hash-table-values"
        ).associations()
    )


def hash_table_to_alist(hash_table):
    return py_to_list(
        cons(key, value)
        for key, value in _require_hash_table(
            hash_table, "hash-table->alist"
        ).associations()
    )


def hash_table_copy(hash_table):
    return _require_hash_table(hash_table, "hash-table-copy").copy(mutable=True)


def hash_table_merge_bang(hash_table1, hash_table2):
    hash_table1 = _require_hash_table(hash_table1, "hash-table-merge!")
    hash_table2 = _require_hash_table(hash_table2, "hash-table-merge!")
    hash_table1.require_mutable()
    for key, value in builtins.list(hash_table2.associations()):
        hash_table_set_bang(hash_table1, key, value)
    return hash_table1


def alist_to_hash_table(
    alist,
    equivalence_function=operator.eq,
    hash_function=hash_value,
    plain_symbols=False,
):
    result = make_hash_table(equivalence_function, hash_function, plain_symbols)
    for association in list_to_py(alist)[0]:
        key = car(association)
        if not hash_table_exists_q(result, key):
            hash_table_set_bang(result, key, cdr(association))
    return result


__all__ = [
    "make_hash_table",
    "hash_table_q",
    "alist_to_hash_table",
    "hash_table_equivalence_function",
    "hash_table_hash_function",
    "hash_table_ref",
    "hash_table_ref_default",
    "hash_table_set_bang",
    "hash_table_delete_bang",
    "hash_table_exists_q",
    "hash_table_update_bang",
    "hash_table_update_bang_default",
    "hash_table_size",
    "hash_table_keys",
    "hash_table_values",
    "hash_table_walk",
    "hash_table_fold",
    "hash_table_to_alist",
    "hash_table_copy",
    "hash_table_merge_bang",
    "hash_value",
    "string_hash",
    "string_ci_hash",
    "hash_by_identity",
]
