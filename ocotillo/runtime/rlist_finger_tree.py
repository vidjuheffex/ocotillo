"""Measured persistent 2–3 finger trees for the SRFI 101 design candidate.

Strict baseline: concatenation and indexed access are logarithmic, repeated
values can be represented logarithmically, but an end operation can cascade.
Not an active Scheme representation. See Hinze and Paterson (JFP 2006).
"""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True, eq=False)
class Leaf:
    value: object
    size = 1


@dataclass(frozen=True, slots=True, eq=False)
class Node:
    items: tuple
    size: int


@dataclass(frozen=True, slots=True, eq=False)
class Single:
    item: object

    @property
    def size(self):
        return self.item.size


@dataclass(frozen=True, slots=True, eq=False)
class Deep:
    prefix: tuple
    middle: object
    suffix: tuple
    size: int


@dataclass(frozen=True, slots=True, eq=False)
class Empty:
    size = 0


EMPTY = Empty()


def _size(items):
    return sum(item.size for item in items)


def _node(items):
    return Node(items, _size(items))


def _deep(prefix, middle, suffix):
    return Deep(prefix, middle, suffix, _size(prefix) + middle.size + _size(suffix))


def _prepend(item, tree):
    if tree is EMPTY:
        return Single(item)
    if isinstance(tree, Single):
        return _deep((item,), EMPTY, (tree.item,))
    p, m, s = tree.prefix, tree.middle, tree.suffix
    if len(p) < 4:
        return _deep((item, *p), m, s)
    return _deep((item, p[0]), _prepend(_node(p[1:]), m), s)


def _snoc(tree, item):
    if tree is EMPTY:
        return Single(item)
    if isinstance(tree, Single):
        return _deep((tree.item,), EMPTY, (item,))
    p, m, s = tree.prefix, tree.middle, tree.suffix
    if len(s) < 4:
        return _deep(p, m, (*s, item))
    return _deep(p, _snoc(m, _node(s[:3])), (s[3], item))


def _digit_tree(items):
    tree = EMPTY
    for item in items:
        tree = _snoc(tree, item)
    return tree


def _deep_left(prefix, middle, suffix):
    if prefix:
        return _deep(prefix, middle, suffix)
    if middle is EMPTY:
        return _digit_tree(suffix)
    node, middle = _pop_left(middle)
    return _deep(node.items, middle, suffix)


def _deep_right(prefix, middle, suffix):
    if suffix:
        return _deep(prefix, middle, suffix)
    if middle is EMPTY:
        return _digit_tree(prefix)
    middle, node = _pop_right(middle)
    return _deep(prefix, middle, node.items)


def _pop_left(tree):
    if isinstance(tree, Single):
        return tree.item, EMPTY
    if tree is EMPTY:
        raise IndexError("empty sequence")
    return tree.prefix[0], _deep_left(tree.prefix[1:], tree.middle, tree.suffix)


def _pop_right(tree):
    if isinstance(tree, Single):
        return EMPTY, tree.item
    if tree is EMPTY:
        raise IndexError("empty sequence")
    return _deep_right(tree.prefix, tree.middle, tree.suffix[:-1]), tree.suffix[-1]


def _nodes(items):
    # The boundary has 2–12 entries. Group it into nodes of arity 2 or 3.
    while len(items) > 4:
        yield _node(items[:3])
        items = items[3:]
    if len(items) == 4:
        yield _node(items[:2])
        yield _node(items[2:])
    elif items:
        yield _node(items)


def _concat(left, between, right):
    if left is EMPTY:
        for item in reversed(between):
            right = _prepend(item, right)
        return right
    if right is EMPTY:
        for item in between:
            left = _snoc(left, item)
        return left
    if isinstance(left, Single):
        return _prepend(left.item, _concat(EMPTY, between, right))
    if isinstance(right, Single):
        return _snoc(_concat(left, between, EMPTY), right.item)
    middle = tuple(_nodes((*left.suffix, *between, *right.prefix)))
    return _deep(left.prefix, _concat(left.middle, middle, right.middle), right.suffix)


def concat(left, right):
    return _concat(left, (), right)


def prepend(value, tree):
    return _prepend(Leaf(value), tree)


def pop_front(tree):
    item, rest = _pop_left(tree)
    return item.value, rest


def repeat(count, value):
    if type(count) is not int or count < 0:
        raise ValueError("expected nonnegative integer")

    def build(n, item):
        if n == 0:
            return EMPTY
        if n == 1:
            return Single(item)
        prefix = 1 + (n - 2) % 3
        middle = build((n - prefix - 1) // 3, _node((item, item, item)))
        return _deep((item,) * prefix, middle, (item,))

    return build(count, Leaf(value))


def from_items(items):
    tree = EMPTY
    for value in items:
        tree = _snoc(tree, Leaf(value))
    return tree


def _check(tree, index):
    if type(index) is not int or not 0 <= index < tree.size:
        raise IndexError("sequence index out of range")


def _digit_split(items, index):
    for i, item in enumerate(items):
        if index < item.size:
            return items[:i], item, index, items[i + 1:]
        index -= item.size
    raise AssertionError("invalid internal measure")


def _split(tree, index):
    if isinstance(tree, Single):
        return EMPTY, tree.item, index, EMPTY
    p, m, s = tree.prefix, tree.middle, tree.suffix
    prefix_size = _size(p)
    if index < prefix_size:
        before, pivot, offset, after = _digit_split(p, index)
        return _digit_tree(before), pivot, offset, _deep_left(after, m, s)
    index -= prefix_size
    if index < m.size:
        ml, node, offset, mr = _split(m, index)
        before, pivot, offset, after = _digit_split(node.items, offset)
        return _deep_right(p, ml, before), pivot, offset, _deep_left(after, mr, s)
    before, pivot, offset, after = _digit_split(s, index - m.size)
    return _deep_right(p, m, before), pivot, offset, _digit_tree(after)


def drop(tree, count):
    if type(count) is not int or not 0 <= count <= tree.size:
        raise IndexError("sequence index out of range")
    if count == 0:
        return tree
    if count == tree.size:
        return EMPTY
    _, pivot, _, after = _split(tree, count)
    return _prepend(pivot, after)


def _at(tree, index):
    # Locate an item at this level, retaining the offset within it.
    while isinstance(tree, Deep):
        p, m, s = tree.prefix, tree.middle, tree.suffix
        prefix_size = _size(p)
        if index < prefix_size:
            _, item, offset, _ = _digit_split(p, index)
            return item, offset
        index -= prefix_size
        if index >= m.size:
            _, item, offset, _ = _digit_split(s, index - m.size)
            return item, offset
        node, offset = _at(m, index)
        _, item, offset, _ = _digit_split(node.items, offset)
        return item, offset
    return tree.item, index


def ref(tree, index):
    _check(tree, index)
    item, offset = _at(tree, index)
    assert offset == 0 and isinstance(item, Leaf)
    return item.value


def _replace_digit(items, index, fn):
    before, item, offset, after = _digit_split(items, index)
    return (*before, fn(item, offset), *after)


def _replace(tree, index, fn):
    if isinstance(tree, Single):
        return Single(fn(tree.item, index))
    p, m, s = tree.prefix, tree.middle, tree.suffix
    ps = _size(p)
    if index < ps:
        return _deep(_replace_digit(p, index, fn), m, s)
    index -= ps
    if index < m.size:
        return _deep(p, _replace(m, index, lambda node, offset: _node(
            _replace_digit(node.items, offset, fn))), s)
    return _deep(p, m, _replace_digit(s, index - m.size, fn))


def replace(tree, index, value):
    _check(tree, index)
    return _replace(tree, index, lambda item, offset: Leaf(value))


def values(tree):
    stack = [tree]
    while stack:
        item = stack.pop()
        if item is EMPTY:
            continue
        if isinstance(item, Leaf):
            yield item.value
        elif isinstance(item, Node):
            stack.extend(reversed(item.items))
        elif isinstance(item, Single):
            stack.append(item.item)
        else:
            stack.extend(reversed((*item.prefix, item.middle, *item.suffix)))
