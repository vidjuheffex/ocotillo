"""Persistent skew-binary random-access pairs and lists for SRFI 101.

Each spine node contains a complete binary tree in preorder. Only the
smallest weight may occur twice. cons merges the first two equal weights,
cdr splits a tree, and indexed updates copy only the path to the element.
"""

from dataclasses import dataclass, field

from ocotillo.runtime import control_runtime
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list

_UNSET = object()


@dataclass(frozen=True, slots=True, eq=False)
class _Tree:
    value: object
    left: object = None
    right: object = None


@dataclass(frozen=True, slots=True, eq=False)
class RPair:
    size: int
    tree: _Tree
    rest: object
    _tail_cache: object = field(default=_UNSET, init=False, repr=False)

    @property
    def car(self):
        return self.tree.value

    @property
    def cdr(self):
        if self._tail_cache is _UNSET:
            if self.size == 1:
                tail = self.rest
            else:
                size = self.size // 2
                tail = RPair(size, self.tree.left,
                             RPair(size, self.tree.right, self.rest))
            object.__setattr__(self, "_tail_cache", tail)
        return self._tail_cache

    def __repr__(self):
        return "#<random-access-pair>"


def rpair_q(value):
    return isinstance(value, RPair)


def _require_pair(value):
    if not rpair_q(value):
        raise TypeError("expected a random-access pair")
    return value


def _index(index):
    if type(index) is not int or index < 0:
        raise ValueError("expected a nonnegative exact integer")
    return index


def rcons(value, tail):
    if rpair_q(tail) and rpair_q(tail.rest) and tail.size == tail.rest.size:
        result = RPair(2 * tail.size + 1,
                       _Tree(value, tail.tree, tail.rest.tree), tail.rest.rest)
    else:
        result = RPair(1, _Tree(value), tail)
    object.__setattr__(result, "_tail_cache", tail)
    return result


def rcar(value):
    return _require_pair(value).car


def rcdr(value):
    return _require_pair(value).cdr


def _from_items(items, tail=()):
    for value in reversed(list(items)):
        tail = rcons(value, tail)
    return tail


def rlist(*items):
    return _from_items(items)


def make_rlist(count, value=False):
    count = _index(count)
    if count == 0:
        return ()
    # Construct one tree at each height; repeated subtrees share storage.
    size, tree = 1, _Tree(value)
    trees = []
    while size <= count:
        trees.append((size, tree))
        size, tree = 2 * size + 1, _Tree(value, tree, tree)
    result = ()
    for size, tree in reversed(trees):
        while count >= size:
            result = RPair(size, tree, result)
            count -= size
    return result


def rlist_q(value):
    while rpair_q(value):
        value = value.rest
    return type(value) is tuple and not value


def rlength(value):
    total = 0
    while rpair_q(value):
        total += value.size
        value = value.rest
    if not rlist_q(value):
        raise TypeError("expected a proper random-access list")
    return total


def rlength_le_q(value, count):
    count = _index(count)
    while count and rpair_q(value):
        count -= value.size
        if count <= 0:
            return True
        value = value.rest
    return count == 0


def _drop_tree(size, tree, index, rest):
    if index == 0:
        return RPair(size, tree, rest)
    if index == size:
        return rest
    half = size // 2
    index -= 1
    if index < half:
        return _drop_tree(half, tree.left, index,
                          RPair(half, tree.right, rest))
    return _drop_tree(half, tree.right, index - half, rest)


def rlist_tail(value, index):
    index = _index(index)
    while index:
        cell = _require_pair(value)
        if index < cell.size:
            return _drop_tree(cell.size, cell.tree, index, cell.rest)
        index -= cell.size
        value = cell.rest
    return value


def _locate(value, index):
    index = _index(index)
    while rpair_q(value):
        if index < value.size:
            return value, index
        index -= value.size
        value = value.rest
    raise IndexError("random-access list index out of range")


def _tree_ref(tree, size, index):
    while index:
        index -= 1
        size //= 2
        if index < size:
            tree = tree.left
        else:
            tree = tree.right
            index -= size
    return tree.value


def rlist_ref(value, index):
    cell, index = _locate(value, index)
    return _tree_ref(cell.tree, cell.size, index)


def _tree_update(tree, size, index, update):
    if index == 0:
        old = tree.value
        return old, _Tree(update(old), tree.left, tree.right)
    index -= 1
    half = size // 2
    if index < half:
        old, left = _tree_update(tree.left, half, index, update)
        return old, _Tree(tree.value, left, tree.right)
    old, right = _tree_update(tree.right, half, index - half, update)
    return old, _Tree(tree.value, tree.left, right)


def _updated(value, index, update):
    index = _index(index)
    prefix = []
    while rpair_q(value) and index >= value.size:
        prefix.append(value)
        index -= value.size
        value = value.rest
    if not rpair_q(value):
        raise IndexError("random-access list index out of range")
    old, tree = _tree_update(value.tree, value.size, index, update)
    result = RPair(value.size, tree, value.rest)
    for cell in reversed(prefix):
        result = RPair(cell.size, cell.tree, result)
    return old, result


def rlist_set(value, index, replacement):
    return _updated(value, index, lambda _: replacement)[1]


def rlist_ref_update(value, index, update):
    old, result = _updated(value, index, update)
    return control_runtime.values(old, result)


def _tree_values(tree):
    stack = [tree]
    while stack:
        tree = stack.pop()
        yield tree.value
        if tree.left is not None:
            stack.extend((tree.right, tree.left))


def _items(value):
    while rpair_q(value):
        yield from _tree_values(value.tree)
        value = value.rest
    if not rlist_q(value):
        raise TypeError("expected a proper random-access list")


def rappend(*values):
    # Matches the reference implementation's linear-time concatenation.
    # The specification's logarithmic append bound remains open.
    if not values:
        return ()
    result = values[-1]
    for value in reversed(values[:-1]):
        result = _from_items(_items(value), result)
    return result


def rreverse(value):
    result = ()
    for item in _items(value):
        result = rcons(item, result)
    return result


def _rows(first, rest):
    inputs = (first, *rest)
    length = rlength(first)
    if any(rlength(value) != length for value in rest):
        raise ValueError("random-access lists must have equal lengths")
    return zip(*(_items(value) for value in inputs))


def rmap(proc, first, *rest):
    return _from_items(proc(*row) for row in _rows(first, rest))


def rfor_each(proc, first, *rest):
    for row in _rows(first, rest):
        proc(*row)


def rlist_to_list(value):
    return py_to_list(_items(value))


def list_to_rlist(value):
    return _from_items(list_to_py(value)[0])


def literal_to_rlist(value):
    # Convert the ordinary literal tree, including nested lists in vectors.
    # Pair cycles cannot be constructed with the persistent representation.
    active = set()
    memo = {}

    def convert(value):
        if type(value) is Pair:
            identity = id(value)
            if identity in active:
                raise ValueError("cyclic quoted random-access pair")
            if identity in memo:
                return memo[identity]
            active.add(identity)
            result = rcons(convert(value.car), convert(value.cdr))
            active.remove(identity)
            memo[identity] = result
            return result
        if type(value) is list:
            if id(value) not in memo:
                vector = []
                memo[id(value)] = vector
                vector.extend(convert(item) for item in value)
            return memo[id(value)]
        return value

    return convert(value)
