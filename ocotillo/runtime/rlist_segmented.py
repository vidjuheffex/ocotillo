"""One-sided regular redundant-digit forest for SRFI 101.

Location namespaces are optional lazy subtree annotations.
Measured 2-3 trees have equal-height children. Neutral runs let a bounded
carry or borrow jump directly to the next non-neutral digit, rather than
traversing a persistent spine.
"""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True, eq=False)
class Leaf:
    value: object
    origin: object = None
    size = 1
    rank = 0


@dataclass(frozen=True, slots=True, eq=False)
class Tree:
    children: tuple
    size: int
    rank: int
    origin: object = None


@dataclass(frozen=True, slots=True, eq=False)
class Run:
    digit: tuple
    rest: object
    size: int


@dataclass(frozen=True, slots=True, eq=False)
class Segment:
    run: Run | None
    digit: tuple
    higher: object
    size: int


EMPTY = None


def size(tree):
    return tree.size if tree is not None else 0


def _link(*children):
    assert 2 <= len(children) <= 3
    assert all(t.rank == children[0].rank for t in children)
    return Tree(children, sum(t.size for t in children), children[0].rank + 1)


def _retag(tree, origin):
    if origin is None or tree.origin is origin:
        return tree
    if isinstance(tree, Leaf):
        return Leaf(tree.value, origin)
    return Tree(tree.children, tree.size, tree.rank, origin)


def _children(tree):
    # Push an overriding location tag only one level. Every child has
    # bounded arity, so carry/borrow still performs bounded work.
    if tree.origin is None:
        return tree.children
    return tuple(_retag(child, tree.origin) for child in tree.children)


def _color(digit):
    return min(3, len(digit))


def _run(digit, rest):
    assert len(digit) == 2
    return Run(digit, rest, sum(t.size for t in digit) + size(rest))


def _segment(run, digit, higher):
    assert 1 <= len(digit) <= 4
    assert higher is None or len(digit) != 2
    return Segment(run, digit, higher,
                   size(run) + sum(t.size for t in digit) + size(higher))


def _put(digit, higher):
    """Prepend one digit, merging a neutral digit into the next run."""
    if len(digit) == 2 and higher is not None:
        return _segment(_run(digit, higher.run), higher.digit, higher.higher)
    return _segment(None, digit, higher)


def _pop(forest):
    """Remove one rank, not one element."""
    if forest.run is None:
        return forest.digit, forest.higher
    run = forest.run
    return run.digit, _segment(run.rest, forest.digit, forest.higher)


def _carry(tree, higher):
    """Insert at a rank with room, or handle a full terminal digit."""
    if higher is None:
        return _put((tree,), None)
    digit, rest = _pop(higher)
    if len(digit) < 4:
        return _put((tree, *digit), rest)
    # Alternating nonterminal extremes make a second full digit possible
    # only at the very top. Never recurse through a run of full digits.
    assert rest is None
    return _put((tree, digit[0]), _put((_link(*digit[1:]),), None))


def _borrow(higher):
    """Remove a tree from a nonempty rank with room to shrink."""
    digit, rest = _pop(higher)
    if len(digit) > 1:
        return digit[0], _put(digit[1:], rest)
    # A singleton next digit is legal only when it is terminal.
    assert rest is None
    return digit[0], None


def _repair(forest, extreme):
    """Flip a conflicting first *nonterminal* extreme beyond a neutral run.

    The alternating-extreme invariant guarantees that the adjacent rank
    can accept a carry/borrow (with the bounded terminal exception). The
    neutral run is reused as-is even when it spans arbitrarily many ranks.
    """
    if forest is None or forest.higher is None or _color(forest.digit) != extreme:
        return forest
    digit, higher = forest.digit, forest.higher
    if extreme == 3:
        higher = _carry(_link(*digit[1:]), higher)
        digit = digit[:1]
    else:
        tree, higher = _borrow(higher)
        digit = (*digit, *_children(tree))
        higher = _repair(higher, 3)
    return _segment(forest.run, digit, higher)


def prepend(value, forest, *, origin=None):
    item = Leaf(value, origin)
    if forest is None:
        return _put((item,), None)
    digit, higher = _pop(forest)
    if len(digit) == 1:
        return _put((item, *digit), higher)
    if len(digit) == 2:
        return _put((item, *digit), _repair(higher, 3))
    if len(digit) == 3:
        return _put((item, *digit), higher)
    return _put((item, digit[0]), _carry(_link(*digit[1:]), higher))


def pop_front(forest):
    if forest is None:
        raise IndexError("empty sequence")
    digit, higher = _pop(forest)
    value = digit[0].value
    if len(digit) >= 3:
        return value, _put(digit[1:], higher)
    if len(digit) == 2:
        return value, _put(digit[1:], _repair(higher, 1))
    if higher is None:
        return value, None
    tree, higher = _borrow(higher)
    children = _children(tree)
    if len(children) == 3:
        higher = _repair(higher, 3)
    return value, _put(children, higher)


def front_leaf(forest):
    if forest is None:
        raise IndexError("empty sequence")
    return (forest.run.digit if forest.run else forest.digit)[0]


def front(forest):
    return front_leaf(forest).value


def from_items(items, *, origin=None):
    forest = None
    for value in reversed(list(items)):
        forest = prepend(value, forest, origin=origin)
    return forest


def repeat(count, value, *, origin=None):
    if type(count) is not int or count < 0:
        raise ValueError("expected a nonnegative integer")
    if not count:
        return None
    item = Leaf(value, origin)
    digits = []
    extreme = 3
    while count:
        if count <= 3:
            digits.append((item,) * count)
            break
        digit = 2 if count % 2 == 0 else extreme
        if digit != 2:
            extreme = 4 - extreme
        digits.append((item,) * digit)
        count = (count - digit) // 2
        item = _link(item, item)
    forest = None
    for digit in reversed(digits):
        forest = _put(digit, forest)
    return forest


def _digits(forest):
    while forest is not None:
        run = forest.run
        while run is not None:
            yield run.digit
            run = run.rest
        yield forest.digit
        forest = forest.higher


def values(forest):
    for digit in _digits(forest):
        for tree in digit:
            stack = [tree]
            while stack:
                node = stack.pop()
                if isinstance(node, Leaf):
                    yield node.value
                else:
                    stack.extend(reversed(node.children))


def _check(forest, index):
    if type(index) is not int or not 0 <= index < size(forest):
        raise IndexError("sequence index out of range")


def _tree_ref(tree, index):
    while not isinstance(tree, Leaf):
        for child in _children(tree):
            if index < child.size:
                tree = child
                break
            index -= child.size
    return tree


def ref_leaf(forest, index):
    _check(forest, index)
    for digit in _digits(forest):
        for tree in digit:
            if index < tree.size:
                return _tree_ref(tree, index)
            index -= tree.size
    raise AssertionError("invalid measure")


def ref(forest, index):
    return ref_leaf(forest, index).value


def _retag_digit(digit, origin):
    if origin is None:
        return digit
    return tuple(_retag(tree, origin) for tree in digit)


def retag(forest, origin):
    """Give a copied finite prefix fresh locations without visiting leaves."""
    result = None
    for digit in reversed(list(_digits(forest))):
        result = _put(_retag_digit(digit, origin), result)
    return result


def _tree_replace(tree, index, value, origin):
    if isinstance(tree, Leaf):
        return Leaf(value, tree.origin if origin is None else origin)
    children = _children(tree)
    for i, child in enumerate(children):
        if index < child.size:
            return _link(*_retag_digit(children[:i], origin),
                         _tree_replace(child, index, value, origin),
                         *children[i + 1:])
        index -= child.size
    raise AssertionError("invalid measure")


def replace(forest, index, value, *, origin=None):
    """Path-copy an update; optionally retag exactly its copied prefix."""
    _check(forest, index)
    prefix = []
    while forest is not None:
        digit, forest = _pop(forest)
        for i, tree in enumerate(digit):
            if index < tree.size:
                new = _tree_replace(tree, index, value, origin)
                forest = _put((*_retag_digit(digit[:i], origin), new, *digit[i + 1:]), forest)
                for old in reversed(prefix):
                    forest = _put(_retag_digit(old, origin), forest)
                return forest
            index -= tree.size
        prefix.append(digit)
    raise AssertionError("invalid measure")


def _pack(children):
    """Group 2–7 same-rank trees into a bounded number of parents."""
    assert 2 <= len(children) <= 7
    result = []
    while len(children) > 3:
        result.append(_link(*children[:2]))
        children = children[2:]
    result.append(_link(*children))
    return tuple(result)


def _join_parts(left, right):
    """Join two trees as one or two trees of the larger original rank."""
    if left.rank == right.rank:
        return left, right
    if left.rank > right.rank:
        parts = _children(left)
        children = (*parts[:-1], *_join_parts(parts[-1], right))
    else:
        parts = _children(right)
        children = (*_join_parts(left, parts[0]), *parts[1:])
    return _pack(children)


def _join(left, right):
    parts = _join_parts(left, right)
    return parts[0] if len(parts) == 1 else _link(*parts)


def _to_tree(forest):
    # Carry at most three trees to the next rank. A lone carry can be one
    # rank shorter, so each join here traverses at most one level.
    carry = ()
    for digit in _digits(forest):
        if carry and carry[0].rank < digit[0].rank:
            assert len(carry) == 1
            assert digit[0].rank == carry[0].rank + 1
            blocks = (*_join_parts(carry[0], digit[0]), *digit[1:])
        else:
            blocks = (*carry, *digit)
        carry = blocks if len(blocks) == 1 else _pack(blocks)
    if not carry:
        return None
    return carry[0] if len(carry) == 1 else _link(*carry)


def _normalized(digit, higher):
    color = _color(digit)
    return _put(digit, higher if color == 2 else _repair(higher, color))


def _unzip(tree):
    # High-to-low right siblings along the left spine, with the final
    # leftmost leaf placed at the start of the lowest digit.
    digits = []
    while isinstance(tree, Tree):
        children = _children(tree)
        digits.append(children[1:])
        tree = children[0]
    if digits:
        digits[-1] = (tree, *digits[-1])
    else:
        digits.append((tree,))
    return digits


def _from_tree(tree):
    forest = None
    for digit in _unzip(tree):
        forest = _normalized(digit, forest)
    return forest


def concat(left, right):
    if left is None:
        return right
    if right is None:
        return left
    return _from_tree(_join(_to_tree(left), _to_tree(right)))


def _suffix_tree(tree, index):
    if index == 0:
        return tree
    children = _children(tree)
    for i, child in enumerate(children):
        if index < child.size:
            result = _suffix_tree(child, index)
            for sibling in children[i + 1:]:
                result = _join(result, sibling)
            return result
        index -= child.size
    raise AssertionError("invalid measure")


def drop(forest, count):
    if type(count) is not int or not 0 <= count <= size(forest):
        raise IndexError("sequence index out of range")
    if count == 0:
        return forest
    if count == size(forest):
        return None
    # Locate the retained leaf. Every preceding rank has at least one
    # tree with 2**rank leaves, so the selected rank is O(log(count+1)).
    while forest is not None:
        digit, forest = _pop(forest)
        for i, tree in enumerate(digit):
            if count < tree.size:
                return _suffix_forest(tree, count, digit[i + 1:], forest)
            count -= tree.size
    raise AssertionError("invalid measure")


def _suffix_forest(tree, offset, following, higher):
    rank = tree.rank
    prefix = _suffix_tree(tree, offset)
    if prefix.rank < rank:
        if not following and higher is not None:
            following, higher = _pop(higher)
            rank += 1
        if not following:
            return _from_tree(prefix)
        parts = _join_parts(prefix, following[0])
        prefix, following = parts[0], (*parts[1:], *following[1:])
    if rank == 0:
        # A single leaf is already a lowest-rank digit.
        return _normalized((prefix, *following), higher)
    assert prefix.rank == rank
    if not following and higher is not None:
        # Fill the one missing rank from the next tree. If its digit is
        # a nonterminal singleton, the regularity invariant permits a
        # bounded repair before removing it.
        if higher.run is None and len(higher.digit) == 1:
            higher = _repair(higher, 1)
        head, rest = _pop(higher)
        tree = head[0]
        higher = _normalized(head[1:], rest) if len(head) > 1 else rest
        following = _children(tree)
    result = _normalized(following, higher) if following else higher
    for digit in _unzip(prefix):
        result = _normalized(digit, result)
    return result


def check_invariants(forest):
    """Audit rank, measures and alternating extremes, for tests only."""
    digits = list(_digits(forest))
    last = None
    total = 0
    seen = set()
    def check_tree(tree):
        if tree in seen:
            return
        seen.add(tree)
        if isinstance(tree, Leaf):
            return
        assert 2 <= len(tree.children) <= 3
        assert all(t.rank == tree.rank - 1 for t in tree.children)
        assert tree.size == sum(t.size for t in tree.children)
        for child in tree.children:
            check_tree(child)
    for rank, digit in enumerate(digits):
        assert 1 <= len(digit) <= 4
        assert all(t.rank == rank for t in digit)
        for tree in digit:
            check_tree(tree)
        total += sum(t.size for t in digit)
        color = _color(digit)
        if rank < len(digits) - 1 and color != 2:
            assert color != last, (rank, [len(d) for d in digits])
            last = color
    assert total == size(forest)
    return True
