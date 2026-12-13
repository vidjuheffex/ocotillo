"""Persistent AVL trees and bitmap-indexed hash-array mapped tries.

Nodes are immutable; updates path-copy only the affected branches. AVL
nodes cache size and height, and join/split preserve untouched subtrees.
HAMT nodes consume five hash bits at a time. Collisions retain explicit
key representatives and use the comparator, never Python equality.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, eq=False)
class AVL:
    key: object
    value: object
    left: AVL | None
    right: AVL | None
    height: int
    size: int


def height(tree):
    return tree.height if tree is not None else 0


def size(tree):
    return tree.size if tree is not None else 0


def _node(key, value, left=None, right=None):
    return AVL(key, value, left, right,
               1 + max(height(left), height(right)),
               1 + size(left) + size(right))


def _balance(key, value, left, right):
    if height(left) > height(right) + 1:
        if height(left.left) < height(left.right):
            pivot = left.right
            left = _node(pivot.key, pivot.value,
                         _node(left.key, left.value, left.left, pivot.left),
                         pivot.right)
        return _node(left.key, left.value, left.left,
                     _node(key, value, left.right, right))
    if height(right) > height(left) + 1:
        if height(right.right) < height(right.left):
            pivot = right.left
            right = _node(pivot.key, pivot.value, pivot.left,
                          _node(right.key, right.value, pivot.right, right.right))
        return _node(right.key, right.value,
                     _node(key, value, left, right.left), right.right)
    return _node(key, value, left, right)


def avl_join(left, key, value, right):
    """Join ordered subtrees around a pivot in O(height difference + 1)."""
    if height(left) > height(right) + 1:
        return _balance(left.key, left.value, left.left,
                        avl_join(left.right, key, value, right))
    if height(right) > height(left) + 1:
        return _balance(right.key, right.value,
                        avl_join(left, key, value, right.left), right.right)
    return _node(key, value, left, right)


def avl_lookup(tree, key, compare):
    while tree is not None:
        order = compare(key, tree.key)
        if order == 0:
            return tree.key, tree.value
        tree = tree.left if order < 0 else tree.right
    return None


def avl_put(tree, key, value, compare, keep=False):
    if tree is None:
        return _node(key, value)
    order = compare(key, tree.key)
    if order == 0:
        return tree if keep else _node(key, value, tree.left, tree.right)
    if order < 0:
        left = avl_put(tree.left, key, value, compare, keep)
        return tree if left is tree.left else _balance(tree.key, tree.value, left, tree.right)
    right = avl_put(tree.right, key, value, compare, keep)
    return tree if right is tree.right else _balance(tree.key, tree.value, tree.left, right)


def avl_extreme(tree, maximum=False):
    if tree is None:
        return None
    while (child := (tree.right if maximum else tree.left)) is not None:
        tree = child
    return tree.key, tree.value


def _pop_min(tree):
    if tree.left is None:
        return tree.key, tree.value, tree.right
    key, value, left = _pop_min(tree.left)
    return key, value, _balance(tree.key, tree.value, left, tree.right)


def avl_delete(tree, key, compare):
    if tree is None:
        return None
    order = compare(key, tree.key)
    if order < 0:
        left = avl_delete(tree.left, key, compare)
        return tree if left is tree.left else _balance(tree.key, tree.value, left, tree.right)
    if order > 0:
        right = avl_delete(tree.right, key, compare)
        return tree if right is tree.right else _balance(tree.key, tree.value, tree.left, right)
    if tree.left is None:
        return tree.right
    if tree.right is None:
        return tree.left
    key, value, right = _pop_min(tree.right)
    return _balance(key, value, tree.left, right)


def avl_split(tree, key, compare):
    """Return (< key, equal entry or None, > key) without scanning."""
    if tree is None:
        return None, None, None
    order = compare(key, tree.key)
    if order == 0:
        return tree.left, (tree.key, tree.value), tree.right
    if order < 0:
        left, middle, right = avl_split(tree.left, key, compare)
        return left, middle, avl_join(right, tree.key, tree.value, tree.right)
    left, middle, right = avl_split(tree.right, key, compare)
    return avl_join(tree.left, tree.key, tree.value, left), middle, right


def avl_neighbor(tree, key, compare, successor=False):
    candidate = None
    while tree is not None:
        order = compare(key, tree.key)
        if (order < 0 and successor) or (order > 0 and not successor):
            candidate = tree.key, tree.value
        if successor:
            tree = tree.left if order < 0 else tree.right
        else:
            tree = tree.right if order > 0 else tree.left
    return candidate


def avl_entries(tree, reverse=False):
    stack = []
    while stack or tree is not None:
        while tree is not None:
            stack.append(tree)
            tree = tree.right if reverse else tree.left
        tree = stack.pop()
        yield tree.key, tree.value
        tree = tree.left if reverse else tree.right


def avl_from_sorted(entries):
    def build(lo, hi):
        if lo >= hi:
            return None
        mid = (lo + hi) // 2
        key, value = entries[mid]
        return _node(key, value, build(lo, mid), build(mid + 1, hi))
    return build(0, len(entries))


_HASH_MASK = (1 << 64) - 1


def hash_code(value):
    if type(value) is not int or value < 0:
        raise ValueError("mapping hash must be a nonnegative exact integer")
    # Hashes may be arbitrary-precision Scheme integers. Reduce them to
    # a portable word, bounding trie height even for adversarial hashes.
    return value & _HASH_MASK


@dataclass(frozen=True, slots=True, eq=False)
class Leaf:
    code: int
    entries: tuple
    size: int


@dataclass(frozen=True, slots=True, eq=False)
class Branch:
    bitmap: int
    children: tuple
    size: int


def _leaf(code, entries):
    return Leaf(code, entries, len(entries))


def _branch(bitmap, children):
    return Branch(bitmap, children, sum(child.size for child in children))


def _bit(code, shift):
    return 1 << ((code >> shift) & 31)


def _index(bitmap, bit):
    return (bitmap & (bit - 1)).bit_count()


def _merge_leaves(a, b, shift):
    bit_a, bit_b = _bit(a.code, shift), _bit(b.code, shift)
    if bit_a == bit_b:
        return _branch(bit_a, (_merge_leaves(a, b, shift + 5),))
    return _branch(bit_a | bit_b, (a, b) if bit_a < bit_b else (b, a))


def hamt_lookup(tree, code, key, equal):
    shift = 0
    while isinstance(tree, Branch):
        bit = _bit(code, shift)
        if not tree.bitmap & bit:
            return None
        tree = tree.children[_index(tree.bitmap, bit)]
        shift += 5
    if tree is not None and tree.code == code:
        for entry in tree.entries:
            if equal(key, entry[0]) is not False:
                return entry
    return None


def hamt_put(tree, code, key, value, equal, keep=False, shift=0):
    if tree is None:
        return _leaf(code, ((key, value),))
    if isinstance(tree, Leaf):
        if tree.code != code:
            return _merge_leaves(tree, _leaf(code, ((key, value),)), shift)
        for i, (old_key, _) in enumerate(tree.entries):
            if equal(key, old_key) is not False:
                if keep:
                    return tree
                return _leaf(code, tree.entries[:i] + ((key, value),) + tree.entries[i+1:])
        return _leaf(code, tree.entries + ((key, value),))
    bit = _bit(code, shift)
    i = _index(tree.bitmap, bit)
    if not tree.bitmap & bit:
        return _branch(tree.bitmap | bit,
                       tree.children[:i] + (_leaf(code, ((key, value),)),) + tree.children[i:])
    old = tree.children[i]
    new = hamt_put(old, code, key, value, equal, keep, shift + 5)
    if new is old:
        return tree
    return _branch(tree.bitmap, tree.children[:i] + (new,) + tree.children[i+1:])


def hamt_delete(tree, code, key, equal, shift=0):
    if tree is None:
        return None
    if isinstance(tree, Leaf):
        if tree.code != code:
            return tree
        for i, (old_key, _) in enumerate(tree.entries):
            if equal(key, old_key) is not False:
                rest = tree.entries[:i] + tree.entries[i+1:]
                return _leaf(code, rest) if rest else None
        return tree
    bit = _bit(code, shift)
    if not tree.bitmap & bit:
        return tree
    i = _index(tree.bitmap, bit)
    old = tree.children[i]
    new = hamt_delete(old, code, key, equal, shift + 5)
    if new is old:
        return tree
    if new is None:
        children = tree.children[:i] + tree.children[i+1:]
        bitmap = tree.bitmap ^ bit
    else:
        children = tree.children[:i] + (new,) + tree.children[i+1:]
        bitmap = tree.bitmap
    if not children:
        return None
    # Collapse a singleton leaf after either removal OR replacement.
    # A deep deletion can turn a child branch into a leaf; propagate
    # that compression all the way back through the shared hash prefix.
    # Never lift a branch: its bitmap is relative to its original depth.
    if len(children) == 1 and isinstance(children[0], Leaf):
        return children[0]
    return _branch(bitmap, children)


def hamt_entries(tree):
    if tree is None:
        return
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, Leaf):
            yield from node.entries
        else:
            stack.extend(reversed(node.children))
