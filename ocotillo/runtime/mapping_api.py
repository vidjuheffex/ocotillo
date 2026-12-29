"""Shared SRFI 146 mapping operations over immutable AVL and HAMT nodes.

The two Scheme libraries instantiate this API with their canonical SRFI
128 comparator accessors. Comparator identity is the equality policy for
key comparators; values use the comparator supplied by the caller.
"""
from dataclasses import dataclass, replace

from ocotillo.runtime import persistent_mappings as pm
from ocotillo.runtime.control_runtime import TailCall, trampolined, values, Values
from ocotillo.runtime.base_runtime import eq_q, eqv_q, equal_q
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list
from ocotillo.runtime.text import string_text

_MISSING = object()


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class _Mapping:
    comparator: object
    type_test: object
    equal: object
    compare: object
    hash: object
    root: object

    def __repr__(self):
        return f"#<{type(self).__name__} size={pm.size(self.root)}>"


class OrderedMapping(_Mapping):
    __slots__ = ()


class HashMapping(_Mapping):
    __slots__ = ()


def _truth(x):
    return x is not False


def _identity(x):
    return x


def _missing():
    raise KeyError("mapping key not found or mapping is empty")


def _two(result):
    if type(result) is not Values or len(result.items) != 2:
        raise TypeError("mapping callback must return exactly two values")
    return result.items


def api_ref(api, name):
    return api[string_text(name, "mapping operation name")]


def make_api(ordered, comparator_q, ordered_q, hashable_q, type_test,
             equality, ordering, hash_function, make_comparator, default_comparator,
             eq_hash, eqv_hash, equal_hash, string_eq, string_ci_eq, string_hash,
             string_ci_hash):
    """Build one complete SRFI 146 interface, with shared operations.

    Comparators are Scheme records, so access their fields through the
    supplied SRFI 128 functions rather than relying on record slot names.
    """
    ordered = _truth(ordered)
    kind = OrderedMapping if ordered else HashMapping

    def require_comparator(cmp):
        if not _truth(comparator_q(cmp)):
            raise TypeError("expected a comparator")
        return cmp

    def is_mapping(obj):
        return type(obj) is kind

    def require(mapping):
        if not is_mapping(mapping):
            raise TypeError("expected an ordered mapping" if ordered else "expected a hashmap")
        return mapping

    def same(first, *rest):
        require(first)
        for other in rest:
            require(other)
            if first.comparator is not other.comparator:
                raise ValueError("different mapping key comparators")
        return first

    def compare_with(cmp):
        if not _truth(ordered_q(cmp)):
            raise ValueError("ordered mapping requires an ordered comparator")
        eq, less = equality(cmp), ordering(cmp)

        def compare(a, b):
            if _truth(eq(a, b)):
                return 0
            if _truth(less(a, b)):
                return -1
            if _truth(less(b, a)):
                return 1
            raise ValueError("comparator does not order unequal mapping keys")

        return compare

    def hash_with(cmp, required):
        eq = equality(cmp)
        # The five exempt predicates need no supplied hash function.
        # Prefer canonical identity hashes for eq? and eqv?, including
        # logical random-access pair identity and exact numeric values.
        if eq is eq_q:
            return eq_hash
        if eq is eqv_q:
            return eqv_hash
        if _truth(hashable_q(cmp)):
            return hash_function(cmp)
        if eq is equal_q:
            return equal_hash
        if eq is string_eq:
            return string_hash
        if eq is string_ci_eq:
            return string_ci_hash
        if required:
            raise ValueError("hashmap requires a hashable comparator")
        return None

    def empty(cmp):
        require_comparator(cmp)
        return kind(cmp, type_test(cmp), equality(cmp),
                    compare_with(cmp) if ordered else None,
                    hash_with(cmp, not ordered), None)

    def empty_like(mapping):
        return replace(mapping, root=None) if mapping.root is not None else mapping

    def rooted(mapping, root):
        return mapping if root is mapping.root else replace(mapping, root=root)

    def check_key(mapping, key):
        if not _truth(mapping.type_test(key)):
            raise TypeError("key rejected by mapping comparator")

    def lookup(mapping, key):
        if not _truth(mapping.type_test(key)):
            return None
        if ordered:
            return pm.avl_lookup(mapping.root, key, mapping.compare)
        return pm.hamt_lookup(mapping.root, pm.hash_code(mapping.hash(key)), key, mapping.equal)

    def put(mapping, key, value, keep=False):
        check_key(mapping, key)
        if ordered:
            return rooted(mapping, pm.avl_put(mapping.root, key, value, mapping.compare, keep))
        return rooted(mapping, pm.hamt_put(mapping.root, pm.hash_code(mapping.hash(key)),
                                          key, value, mapping.equal, keep))

    def erase(mapping, key):
        if not _truth(mapping.type_test(key)):
            return mapping
        if ordered:
            return rooted(mapping, pm.avl_delete(mapping.root, key, mapping.compare))
        return rooted(mapping, pm.hamt_delete(mapping.root, pm.hash_code(mapping.hash(key)),
                                             key, mapping.equal))

    def entries(mapping, reverse=False):
        require(mapping)
        if ordered:
            return pm.avl_entries(mapping.root, reverse)
        return pm.hamt_entries(mapping.root)

    def pairs(args):
        if len(args) % 2:
            raise ValueError("expected alternating keys and values")
        return zip(args[::2], args[1::2])

    def alist_entries(alist):
        for entry in list_to_py(alist)[0]:
            if not isinstance(entry, Pair):
                raise TypeError("expected an association pair")
            yield entry.car, entry.cdr

    def unfolding(stop, mapper, successor, seed):
        while not _truth(stop(seed)):
            yield _two(mapper(seed))
            seed = successor(seed)

    def build(mapping, items, keep=True):
        for key, value in items:
            mapping = put(mapping, key, value, keep)
        return mapping

    def sorted_build(mapping, items, strict=False):
        # Validate monotonicity and domains while consuming the stream.
        # Duplicate adjacent keys in /ordered constructors keep the first.
        result = []
        for key, value in items:
            check_key(mapping, key)
            if result:
                order = mapping.compare(result[-1][0], key)
                if order > 0 or (strict and order == 0):
                    raise ValueError("keys are not in the required order")
                if order == 0:
                    continue
            result.append((key, value))
        return rooted(mapping, pm.avl_from_sorted(result))

    def construct(cmp, *args):
        return build(empty(cmp), pairs(args))

    def unfold(stop, mapper, successor, seed, cmp):
        return build(empty(cmp), unfolding(stop, mapper, successor, seed))

    def contains(mapping, key):
        return lookup(require(mapping), key) is not None

    def is_empty(mapping):
        return require(mapping).root is None

    def disjoint(a, b):
        same(a, b)
        if pm.size(a.root) > pm.size(b.root):
            a, b = b, a
        return all(lookup(b, key) is None for key, _ in entries(a))

    @trampolined
    def ref(mapping, key, failure=_missing, success=_identity):
        entry = lookup(require(mapping), key)
        return TailCall(failure) if entry is None else TailCall(success, entry[1])

    def ref_default(mapping, key, default):
        entry = lookup(require(mapping), key)
        return default if entry is None else entry[1]

    def key_comparator(mapping):
        return require(mapping).comparator

    def adjoin(mapping, *args):
        return build(require(mapping), pairs(args))

    def set_entries(mapping, *args):
        return build(require(mapping), pairs(args), False)

    def replace_entry(mapping, key, value):
        require(mapping)
        return mapping if lookup(mapping, key) is None else put(mapping, key, value)

    def delete(mapping, *keys):
        require(mapping)
        for key in keys:
            mapping = erase(mapping, key)
        return mapping

    def delete_all(mapping, keys):
        return delete(mapping, *list_to_py(keys)[0])

    def intern(mapping, key, failure):
        require(mapping)
        entry = lookup(mapping, key)
        if entry is not None:
            return values(mapping, entry[1])
        check_key(mapping, key)
        value = failure()
        return values(put(mapping, key, value), value)

    def update(mapping, key, updater, failure=_missing, success=_identity):
        require(mapping)
        return put(mapping, key, updater(ref(mapping, key, failure, success)))

    def update_default(mapping, key, updater, default):
        return update(mapping, key, updater, lambda: default)

    @trampolined
    def pop(mapping, failure=_missing):
        require(mapping)
        entry = next(entries(mapping), None)
        if entry is None:
            return TailCall(failure)
        key, value = entry
        return values(erase(mapping, key), key, value)

    def search(mapping, key, failure, success):
        require(mapping)
        entry = lookup(mapping, key)
        # The callbacks' continuation arguments are only valid during
        # this invocation. In valid tail context, the returned multiple
        # values are exactly those produced by one continuation.
        active = True
        answer = _MISSING

        def finish(result, obj):
            nonlocal answer
            if not active or answer is not _MISSING:
                raise RuntimeError("mapping-search continuation is no longer active")
            answer = values(result, obj)
            return answer

        def insert(value, obj):
            return finish(put(mapping, key, value), obj)

        def ignore(obj):
            return finish(mapping, obj)

        def change(new_key, new_value, obj):
            check_key(mapping, new_key)
            return finish(put(erase(mapping, key), new_key, new_value), obj)

        def remove(obj):
            return finish(erase(mapping, key), obj)

        try:
            result = (failure(insert, ignore) if entry is None else
                      success(*entry, change, remove))
            if answer is _MISSING or result is not answer:
                raise RuntimeError("mapping-search callback must tail-call its continuation")
            return result
        finally:
            active = False

    def size(mapping):
        return pm.size(require(mapping).root)

    @trampolined
    def find(pred, mapping, failure):
        for key, value in entries(mapping):
            if _truth(pred(key, value)):
                return values(key, value)
        return TailCall(failure)

    def count(pred, mapping):
        return sum(_truth(pred(key, value)) for key, value in entries(mapping))

    def any_q(pred, mapping):
        return any(_truth(pred(key, value)) for key, value in entries(mapping))

    def every_q(pred, mapping):
        return all(_truth(pred(key, value)) for key, value in entries(mapping))

    def keys(mapping):
        return py_to_list(key for key, _ in entries(mapping))

    def vals(mapping):
        return py_to_list(value for _, value in entries(mapping))

    def both_entries(mapping):
        ks, vs = [], []
        for key, value in entries(mapping):
            ks.append(key)
            vs.append(value)
        return values(py_to_list(ks), py_to_list(vs))

    def map_items(proc, mapping):
        for key, value in entries(mapping):
            yield _two(proc(key, value))

    def map_to(proc, cmp, mapping):
        return build(empty(cmp), map_items(proc, mapping))

    map_to._scheme_native_callback = True

    def map_list(proc, mapping):
        return py_to_list(proc(key, value) for key, value in entries(mapping))

    def for_each(proc, mapping):
        for key, value in entries(mapping):
            proc(key, value)

    def fold(proc, seed, mapping):
        for key, value in entries(mapping):
            seed = proc(key, value, seed)
        return seed

    fold._scheme_fold_entries = entries

    def filter_entries(pred, mapping):
        require(mapping)
        result = mapping
        for key, value in entries(mapping):
            if not _truth(pred(key, value)):
                result = erase(result, key)
        return result

    def remove_entries(pred, mapping):
        return filter_entries(lambda k, v: not _truth(pred(k, v)), mapping)

    def partition(pred, mapping):
        require(mapping)
        yes, no = empty_like(mapping), empty_like(mapping)
        for key, value in entries(mapping):
            if _truth(pred(key, value)):
                yes = put(yes, key, value)
            else:
                no = put(no, key, value)
        return values(yes, no)

    def to_alist(mapping):
        return py_to_list(Pair(key, value) for key, value in entries(mapping))

    def from_alist(cmp, alist):
        return build(empty(cmp), alist_entries(alist))

    def adjoin_alist(mapping, alist):
        return build(require(mapping), alist_entries(alist))

    def subset(a, b, eq):
        if pm.size(a.root) > pm.size(b.root):
            return False
        for key, value in entries(a):
            other = lookup(b, key)
            if other is None or not _truth(eq(value, other[1])):
                return False
        return True

    def equal_maps(cmp, first, *rest):
        require_comparator(cmp)
        require(first)
        for other in rest:
            require(other)
            if first.comparator is not other.comparator:
                return False
        eq = equality(cmp)
        return all(pm.size(first.root) == pm.size(other.root) and subset(first, other, eq)
                   for other in rest)

    def submaps(cmp, first, rest, strict=False, reverse=False):
        require_comparator(cmp)
        same(first, *rest)
        eq = equality(cmp)
        all_maps = (first, *rest)
        for a, b in zip(all_maps, all_maps[1:]):
            if reverse:
                a, b = b, a
            if strict and pm.size(a.root) >= pm.size(b.root):
                return False
            if not subset(a, b, eq):
                return False
        return True

    def union(first, *rest):
        same(first, *rest)
        for other in rest:
            first = build(first, entries(other))
        return first

    def intersection(first, *rest):
        same(first, *rest)
        return filter_entries(lambda k, v: all(lookup(m, k) is not None for m in rest), first)

    def difference(first, *rest):
        same(first, *rest)
        return filter_entries(lambda k, v: all(lookup(m, k) is None for m in rest), first)

    def xor(a, b):
        same(a, b)
        result = difference(a, b)
        return build(result, ((k, v) for k, v in entries(b) if lookup(a, k) is None))

    def make_map_comparator(cmp):
        require_comparator(cmp)
        veq = equality(cmp)
        vless = ordering(cmp) if _truth(ordered_q(cmp)) else None
        vhash = hash_with(cmp, False)

        def map_equal(a, b):
            return equal_maps(cmp, a, b)

        def map_less(a, b):
            same(a, b)
            # Lexicographic order, not the subset relation.
            left, right = entries(a), entries(b)
            while True:
                x, y = next(left, None), next(right, None)
                if x is None or y is None:
                    return x is None and y is not None
                korder = a.compare(x[0], y[0])
                if korder:
                    return korder < 0
                if not _truth(veq(x[1], y[1])):
                    if vless is None:
                        raise ValueError("value comparator has no ordering")
                    return _truth(vless(x[1], y[1]))

        def map_hash(mapping):
            require(mapping)
            # Order-independent hash over associations. An unhashable
            # component contributes zero, preserving equality consistency.
            total = pm.size(mapping.root)
            for key, value in entries(mapping):
                kh = pm.hash_code(mapping.hash(key)) if mapping.hash is not None else 0
                vh = pm.hash_code(vhash(value)) if vhash is not None else 0
                total += hash((kh, vh))
            return total & ((1 << 64) - 1)

        return make_comparator(is_mapping, map_equal,
                               map_less if ordered else False, map_hash)

    api = {
        "mapping": construct, "mapping-unfold": unfold, "mapping?": is_mapping,
        "mapping-contains?": contains, "mapping-empty?": is_empty,
        "mapping-disjoint?": disjoint, "mapping-ref": ref,
        "mapping-ref/default": ref_default, "mapping-key-comparator": key_comparator,
        "mapping-adjoin": adjoin, "mapping-set": set_entries, "mapping-replace": replace_entry,
        "mapping-delete": delete, "mapping-delete-all": delete_all,
        "mapping-intern": intern, "mapping-update": update,
        "mapping-update/default": update_default, "mapping-pop": pop, "mapping-search": search,
        "mapping-size": size, "mapping-find": find, "mapping-count": count,
        "mapping-any?": any_q, "mapping-every?": every_q, "mapping-keys": keys,
        "mapping-values": vals, "mapping-entries": both_entries, "mapping-map": map_to,
        "mapping-map->list": map_list, "mapping-for-each": for_each, "mapping-fold": fold,
        "mapping-filter": filter_entries, "mapping-remove": remove_entries,
        "mapping-partition": partition, "mapping-copy": require, "mapping->alist": to_alist,
        "alist->mapping": from_alist, "alist->mapping!": adjoin_alist,
        "mapping=?": equal_maps,
        "mapping<?": lambda cmp, first, *rest: submaps(cmp, first, rest, strict=True),
        "mapping>?": lambda cmp, first, *rest: submaps(cmp, first, rest, strict=True, reverse=True),
        "mapping<=?": lambda cmp, first, *rest: submaps(cmp, first, rest),
        "mapping>=?": lambda cmp, first, *rest: submaps(cmp, first, rest, reverse=True),
        "mapping-union": union, "mapping-intersection": intersection,
        "mapping-difference": difference, "mapping-xor": xor,
        "make-mapping-comparator": make_map_comparator,
        "mapping-comparator": make_map_comparator(default_comparator()),
    }
    for name in ("adjoin", "set", "replace", "delete", "delete-all", "intern", "update",
                 "pop", "search", "filter", "remove", "partition", "union",
                 "intersection", "difference", "xor"):
        api["mapping-" + name + "!"] = api["mapping-" + name]
    api["mapping-update!/default"] = update_default

    if ordered:
        def construct_ordered(cmp, *args):
            return sorted_build(empty(cmp), pairs(args))

        def unfold_ordered(stop, mapper, successor, seed, cmp):
            return sorted_build(empty(cmp), unfolding(stop, mapper, successor, seed))

        def alist_ordered(cmp, alist):
            return sorted_build(empty(cmp), alist_entries(alist))

        def alist_ordered_adjoin(mapping, alist):
            require(mapping)
            other = sorted_build(empty_like(mapping), alist_entries(alist))
            return union(mapping, other)

        def extreme(mapping, maximum=False):
            entry = pm.avl_extreme(require(mapping).root, maximum)
            if entry is None:
                raise KeyError("mapping is empty")
            return entry

        @trampolined
        def predecessor(mapping, key, failure):
            require(mapping)
            check_key(mapping, key)
            entry = pm.avl_neighbor(mapping.root, key, mapping.compare)
            return TailCall(failure) if entry is None else entry[0]

        @trampolined
        def successor(mapping, key, failure):
            require(mapping)
            check_key(mapping, key)
            entry = pm.avl_neighbor(mapping.root, key, mapping.compare, True)
            return TailCall(failure) if entry is None else entry[0]

        def split_parts(mapping, key):
            require(mapping)
            check_key(mapping, key)
            left, mid, right = pm.avl_split(mapping.root, key, mapping.compare)
            if mid is None:
                return (rooted(mapping, left), rooted(mapping, left), empty_like(mapping),
                        rooted(mapping, right), rooted(mapping, right))
            k, v = mid
            return (rooted(mapping, left), rooted(mapping, pm.avl_join(left, k, v, None)),
                    rooted(mapping, pm.avl_join(None, k, v, None)),
                    rooted(mapping, pm.avl_join(None, k, v, right)), rooted(mapping, right))

        def split(mapping, key):
            return values(*split_parts(mapping, key))

        def catenate(cmp, a, key, value, b):
            require(a)
            require(b)
            result = empty(cmp)
            check_key(result, key)
            if cmp is a.comparator and cmp is b.comparator:
                if a.root is not None and result.compare(extreme(a, True)[0], key) >= 0:
                    raise ValueError("left mapping does not precede pivot")
                if b.root is not None and result.compare(key, extreme(b)[0]) >= 0:
                    raise ValueError("pivot does not precede right mapping")
                return rooted(result, pm.avl_join(a.root, key, value, b.root))
            # Explicit comparator form can construct a different mapping
            # domain, provided the entire concatenated order is strict.
            def items():
                yield from entries(a)
                yield key, value
                yield from entries(b)
            return sorted_build(result, items(), True)

        def catenate_bang(a, key, value, b):
            same(a, b)
            return catenate(a.comparator, a, key, value, b)

        def map_monotone(proc, cmp, mapping):
            return sorted_build(empty(cmp), map_items(proc, mapping), True)

        def fold_reverse(proc, seed, mapping):
            for key, value in entries(mapping, True):
                seed = proc(key, value, seed)
            return seed

        api.update({
            "mapping/ordered": construct_ordered, "mapping-unfold/ordered": unfold_ordered,
            "alist->mapping/ordered": alist_ordered, "alist->mapping/ordered!": alist_ordered_adjoin,
            "mapping-min-key": lambda m: extreme(m)[0],
            "mapping-max-key": lambda m: extreme(m, True)[0],
            "mapping-min-value": lambda m: extreme(m)[1],
            "mapping-max-value": lambda m: extreme(m, True)[1],
            "mapping-min-entry": lambda m: values(*extreme(m)),
            "mapping-max-entry": lambda m: values(*extreme(m, True)),
            "mapping-key-predecessor": predecessor, "mapping-key-successor": successor,
            "mapping-split": split, "mapping-split!": split,
            "mapping-catenate": catenate, "mapping-catenate!": catenate_bang,
            "mapping-map/monotone": map_monotone, "mapping-map/monotone!": map_monotone,
            "mapping-fold/reverse": fold_reverse,
        })
        for i, symbol in enumerate(("<", "<=", "=", ">=", ">")):
            def range_op(mapping, key, index=i):
                return split_parts(mapping, key)[index]
            api["mapping-range" + symbol] = range_op
            api["mapping-range" + symbol + "!"] = range_op
    return api
