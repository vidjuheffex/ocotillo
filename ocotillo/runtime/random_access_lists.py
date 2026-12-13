"""Persistent random-access pairs backed by a regular measured forest.

Finite logical locations are (origin, remaining length). Copying a prefix
assigns it a fresh origin; a retained suffix keeps its locations regardless
of how the measured forest is rebuilt. Scheme identity uses these logical
locations, not an amortized dictionary of Python wrapper objects.
Quoted cdr cycles use finite cycle descriptors rather than infinite trees.
"""
from dataclasses import dataclass, field
from threading import Lock

from ocotillo.runtime import control_runtime, rlist_segmented as seq
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list

_UNSET = object()
_TAIL_LOCK = Lock()


class _Origin:
    __slots__ = ()


@dataclass(frozen=True, slots=True, eq=False)
class _Cycle:
    cells: tuple


@dataclass(frozen=True, slots=True, eq=False)
class RPair:
    forest: object
    terminal: object
    cycle: _Cycle | None = None
    cycle_index: int = 0
    _tail_cache: object = field(default=_UNSET, init=False, repr=False)

    @property
    def car(self):
        return seq.front(self.forest)

    @property
    def cdr(self):
        if self.cycle is not None:
            return self.terminal
        if self._tail_cache is _UNSET:
            _, rest = seq.pop_front(self.forest)
            tail = _pair(rest, self.terminal)
            with _TAIL_LOCK:
                if self._tail_cache is _UNSET:
                    object.__setattr__(self, "_tail_cache", tail)
        return self._tail_cache

    @property
    def location(self):
        return seq.front_leaf(self.forest).origin, seq.size(self.forest)

    def same_location(self, other):
        origin, remaining = self.location
        other_origin, other_remaining = other.location
        return origin is other_origin and remaining == other_remaining

    def __repr__(self):
        return "#<random-access-pair>"


def _pair(forest, terminal, shell=None):
    if forest is None:
        assert shell is None
        return terminal
    if shell is None:
        return RPair(forest, terminal)
    RPair.__init__(shell, forest, terminal)
    return shell


def _parts(value):
    # A cyclic cell is a terminal for a finite measured prefix. Never
    # flatten its next pointer into a forest as though the cycle were finite.
    if isinstance(value, RPair) and value.cycle is None:
        return value.forest, value.terminal
    return None, value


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


def _cons(value, tail, shell=None):
    forest, terminal = _parts(tail)
    pair = _pair(seq.prepend(value, forest, origin=_Origin()), terminal, shell)
    object.__setattr__(pair, "_tail_cache", tail)
    return pair


def rcons(value, tail):
    return _cons(value, tail)


def rcar(value):
    return _require_pair(value).car


def rcdr(value):
    return _require_pair(value).cdr


def _from_items(items, tail=()):
    prefix = seq.from_items(items, origin=_Origin())
    if prefix is None:
        return tail
    rest, terminal = _parts(tail)
    return _pair(seq.concat(prefix, rest), terminal)


def rlist(*items):
    return _from_items(items)


def make_rlist(count, value=False):
    return _pair(seq.repeat(_index(count), value, origin=_Origin()), ())


def _null(value):
    return type(value) is tuple and not value


def rlist_q(value):
    if not rpair_q(value):
        return _null(value)
    return value.cycle is None and _null(value.terminal)


def rlength(value):
    if not rlist_q(value):
        raise TypeError("expected a proper random-access list")
    return seq.size(value.forest) if rpair_q(value) else 0


def rlength_le_q(value, count):
    count = _index(count)
    if count == 0:
        return True
    if not rpair_q(value):
        return False
    return value.cycle is not None or rpair_q(value.terminal) or count <= seq.size(value.forest)


def _cycle_tail(value, count):
    cells = value.cycle.cells
    return cells[(value.cycle_index + count) % len(cells)]


def rlist_tail(value, index):
    index = _index(index)
    if not index:
        return value
    cell = _require_pair(value)
    if index == 1:
        return cell.cdr
    if cell.cycle is not None:
        return _cycle_tail(cell, index)
    count = seq.size(cell.forest)
    if index <= count:
        return _pair(seq.drop(cell.forest, index), cell.terminal)
    if rpair_q(cell.terminal):
        return _cycle_tail(cell.terminal, index - count)
    raise IndexError("random-access list index out of range")


def rlist_ref(value, index):
    index = _index(index)
    cell = _require_pair(value)
    if cell.cycle is not None:
        return _cycle_tail(cell, index).car
    count = seq.size(cell.forest)
    if index < count:
        return seq.ref(cell.forest, index)
    if rpair_q(cell.terminal):
        return _cycle_tail(cell.terminal, index - count).car
    raise IndexError("random-access list index out of range")


def _one_value(result):
    if isinstance(result, control_runtime.Values):
        raise TypeError("expected a single value from callback")
    return result


def _updated(value, index, update):
    index = _index(index)
    old = rlist_ref(value, index)
    replacement = _one_value(update(old))
    if value.cycle is None and index < seq.size(value.forest):
        forest = seq.replace(value.forest, index, replacement, origin=_Origin())
        return old, _pair(forest, value.terminal)
    # A quoted cyclic chain has no finite length n. Copying a finite prefix
    # uses O(k+1) work, then shares the original cyclic suffix.
    items = []
    current = value
    for _ in range(index):
        items.append(current.car)
        current = current.cdr
    items.append(replacement)
    return old, _from_items(items, current.cdr)


def rlist_set(value, index, replacement):
    return _updated(value, index, lambda _: replacement)[1]


def rlist_ref_update(value, index, update):
    old, result = _updated(value, index, update)
    return control_runtime.values(old, result)


def _items(value):
    if not rlist_q(value):
        raise TypeError("expected a proper random-access list")
    if rpair_q(value):
        yield from seq.values(value.forest)


def rappend(*values):
    if not values:
        return ()
    if len(values) == 1:
        return values[0]
    forest, terminal = _parts(values[-1])
    origin = _Origin()
    for value in reversed(values[:-1]):
        if not rlist_q(value):
            raise TypeError("append expects proper lists before its final argument")
        if rpair_q(value):
            forest = seq.concat(seq.retag(value.forest, origin), forest)
    return _pair(forest, terminal)


def rreverse(value):
    return _from_items(reversed(list(_items(value))))


def _rows(first, rest):
    inputs = (first, *rest)
    length = rlength(first)
    if any(rlength(value) != length for value in rest):
        raise ValueError("random-access lists must have equal lengths")
    return zip(*(_items(value) for value in inputs))


def rmap(proc, first, *rest):
    return _from_items(_one_value(proc(*row)) for row in _rows(first, rest))


def rfor_each(proc, first, *rest):
    for row in _rows(first, rest):
        proc(*row)


def rlist_to_list(value):
    return py_to_list(_items(value))


def list_to_rlist(value):
    return _from_items(list_to_py(value)[0])


def literal_to_rlist(value):
    """Convert a datum graph, preserving shared and cyclic locations."""
    memo = {}
    pairs, vectors = [], []
    pending = [value]
    while pending:
        item = pending.pop()
        key = id(item)
        if key in memo:
            continue
        if type(item) is Pair:
            memo[key] = object.__new__(RPair)
            pairs.append(item)
            pending.extend((item.car, item.cdr))
        elif type(item) is list:
            memo[key] = []
            vectors.append(item)
            pending.extend(item)

    def converted(item):
        return memo.get(id(item), item)

    initialized = set()
    for item in pairs:
        chain = []
        active = {}
        while type(item) is Pair and id(item) not in initialized:
            key = id(item)
            if key in active:
                start = active[key]
                cycle_items = chain[start:]
                cells = tuple(memo[id(part)] for part in cycle_items)
                cycle = _Cycle(cells)
                for index, (part, shell) in enumerate(zip(cycle_items, cells)):
                    forest = seq.prepend(converted(part.car), None, origin=_Origin())
                    RPair.__init__(shell, forest, cells[(index + 1) % len(cells)], cycle, index)
                    initialized.add(id(part))
                del chain[start:]
                break
            active[key] = len(chain)
            chain.append(item)
            item = item.cdr
        for item in reversed(chain):
            _cons(converted(item.car), converted(item.cdr), memo[id(item)])
            initialized.add(id(item))

    for vector in vectors:
        memo[id(vector)].extend(converted(item) for item in vector)
    return converted(value)
