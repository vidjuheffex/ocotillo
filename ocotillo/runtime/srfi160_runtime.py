"""Packed numeric vectors and the type-specific procedures of SRFI 160."""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from functools import partial
from itertools import chain
import math

from ocotillo import names
from ocotillo.runtime import ports, printer
from ocotillo.runtime.control_runtime import Values, values


@dataclass(frozen=True, slots=True)
class VectorType:
    """Element type and native storage format for one SRFI 160 library."""

    tag: str
    code: str

    @property
    def is_complex(self):
        return self.tag.startswith("c")

    def accepts(self, item):
        category = self.tag[0]
        if category == "c":
            return isinstance(item, (float, complex))
        if category == "f":
            return isinstance(item, float)
        if type(item) is not int:
            return False
        low, high = _INTEGER_RANGES[self.tag]
        return low <= item < high

    def check_element(self, item):
        if not self.accepts(item):
            raise TypeError(f"{item!r} is not a valid {self.tag}vector element")
        return item

    def matches(self, vector):
        if self.tag == "u8":
            return isinstance(vector, bytearray)
        return isinstance(vector, NumericVector) and vector.kind is self

    def check(self, vector):
        if not self.matches(vector):
            raise TypeError(f"expected a {self.tag}vector, got {vector!r}")
        return vector

    def pack(self, elements, *, stable=False):
        """Validate elements and pack them without repeated type dispatch.

        Only pass stable=True for an immutable argument tuple or an owned
        sequence snapshot. Validate that sequence before letting the native
        constructor consume it directly. Other iterables are checked in one
        pass, without assuming they can be traversed twice.
        """
        category = self.tag[0]
        if category == "c":
            checked = (
                part for item in map(self.check_element, elements)
                for part in (item.real, item.imag)
            )
        elif stable:
            if category == "f":
                valid = all(isinstance(item, float) for item in elements)
            else:
                low, high = _INTEGER_RANGES[self.tag]
                valid = all(type(item) is int and low <= item < high for item in elements)
            # Use the existing checked path to report the first bad element.
            checked = elements if valid else map(self.check_element, elements)
        elif category == "f":
            checked = (
                item if isinstance(item, float) else self.check_element(item)
                for item in elements
            )
        else:
            low, high = _INTEGER_RANGES[self.tag]
            checked = (
                item if type(item) is int and low <= item < high
                else self.check_element(item) for item in elements
            )
        if self.tag == "u8":
            return bytearray(checked)
        return NumericVector(self, array(self.code, checked))


# int/short/long-long and float/double have these widths on the supported
# CPython platforms, including Emscripten. Complex storage interleaves two
# real components, so it also works on Python versions before 3.14.
_TYPES = {
    tag: VectorType(tag, code)
    for tag, code in (
        ("u8", "B"),
        ("s8", "b"),
        ("u16", "H"),
        ("s16", "h"),
        ("u32", "I"),
        ("s32", "i"),
        ("u64", "Q"),
        ("s64", "q"),
        ("f32", "f"),
        ("f64", "d"),
        ("c64", "f"),
        ("c128", "d"),
    )
}
def _integer_bounds(tag):
    bits = int(tag[1:])
    if tag[0] == "s":
        return -(1 << (bits - 1)), 1 << (bits - 1)
    return 0, 1 << bits


_INTEGER_RANGES = {
    tag: _integer_bounds(tag) for tag in _TYPES if tag[0] in "su"
}
_UNSPECIFIED = object()


class NumericVector:
    """Fixed-length Scheme vector with a Python-compatible packed buffer."""

    __slots__ = ("kind", "_data")

    def __init__(self, kind, data):
        self.kind = kind
        self._data = data

    def __getstate__(self):
        # Descriptors are canonical runtime objects, not serialized values.
        # Keep the packed array intact, including interleaved complex data.
        return self.kind.tag, self._data

    def __setstate__(self, state):
        tag, data = state
        if tag is None:
            # Older releases used the default slotted-object pickle state:
            # (None, {"kind": VectorType(...), "_data": array(...)}).
            tag, data = data["kind"].tag, data["_data"]
        self.kind = _TYPES[tag]
        self._data = data

    def __buffer__(self, flags):
        return memoryview(self._data)

    def __len__(self):
        return len(self._data) // (2 if self.kind.is_complex else 1)

    def __iter__(self):
        items = iter(self._data)
        if self.kind.is_complex:
            return (complex(real, imag) for real, imag in zip(items, items))
        return items

    def __getitem__(self, index):
        if isinstance(index, slice):
            start, end, step = index.indices(len(self))
            if step != 1:
                return self.kind.pack(self[i] for i in range(start, end, step))
            width = 2 if self.kind.is_complex else 1
            return NumericVector(self.kind, self._data[start * width : end * width])
        if self.kind.is_complex:
            return complex(self._data[2 * index], self._data[2 * index + 1])
        return self._data[index]

    def __setitem__(self, index, item):
        self.kind.check_element(item)
        if self.kind.is_complex:
            self._data[2 * index] = item.real
            self._data[2 * index + 1] = item.imag
        else:
            self._data[index] = item

    def __repr__(self):
        elements = " ".join(printer.write_string(item) for item in self)
        return f"#{self.kind.tag}({elements})"

    def __eq__(self, other):
        return self.kind.matches(other) and self._data == other._data


def from_elements(tag, elements):
    """Construct a vector of the named element type from a Python iterable."""
    return _TYPES[tag].pack(elements)


def _nonnegative(value):
    if type(value) is not int or value < 0:
        raise ValueError(f"expected an exact nonnegative integer, got {value!r}")
    return value


def _bounds(vector, start, end):
    end = len(vector) if end is None else end
    if not 0 <= _nonnegative(start) <= _nonnegative(end) <= len(vector):
        raise IndexError(f"invalid vector range [{start}, {end})")
    return start, end


def _index(vector, index):
    if not _nonnegative(index) < len(vector):
        raise IndexError(f"vector index out of range: {index}")
    return index


def _packed_storage(kind, vector):
    """Return native storage only for canonical, unmodified runtime types."""
    if kind.tag == "u8":
        return vector if type(vector) is bytearray else None
    if type(vector) is NumericVector and vector.kind is kind:
        data = vector._data
        if (type(data) is array and data.typecode == kind.code
                and (not kind.is_complex or len(data) % 2 == 0)):
            return data
    return None


def _reverse_storage(data, width):
    if width == 1:
        data.reverse()
    else:
        # Reverse logical pairs, not the individual real/imaginary components.
        # Both right-hand slices are made before either assignment.
        data[::2], data[1::2] = data[-2::-2], data[-1::-2]


def _list_items(sequence):
    from ocotillo.runtime.pairs import list_to_py

    return list_to_py(sequence)[0]


def _scheme_list(items):
    from ocotillo.runtime.pairs import py_to_list

    return py_to_list(items)


def _unfold(kind, proc, vector, start, end, seed, right):
    start, end = _bounds(vector, start, end)
    indices = range(start, end)
    for index in reversed(indices) if right else indices:
        result = proc(index, seed)
        if not isinstance(result, Values) or len(result.items) != 2:
            raise TypeError("vector-unfold requires two values from the procedure")
        item, seed = result.items
        vector[index] = kind.check_element(item)
    return vector


@dataclass(frozen=True, slots=True, eq=False)
class VectorLibrary:
    """Operations shared by the twelve type-specific Scheme libraries."""

    kind: VectorType

    def make(self, size, fill=_UNSPECIFIED):
        size = _nonnegative(size)
        if fill is _UNSPECIFIED:
            fill = 0.0 if self.kind.code in ("f", "d") else 0
        unit = self.kind.pack((fill,))
        if isinstance(unit, bytearray):
            return unit * size
        return NumericVector(self.kind, unit._data * size)

    def vector(self, *elements):
        return self.kind.pack(elements, stable=True)

    def length(self, vector):
        kind = self.kind
        if type(vector) is NumericVector and vector.kind is kind and kind.tag != "u8":
            size = len(vector._data)
            return size // 2 if kind.tag[0] == "c" else size
        if type(vector) is bytearray and kind.tag == "u8":
            return len(vector)
        return len(kind.check(vector))

    def ref(self, vector, index):
        kind = self.kind
        # For the actual runtime storage, the native subscript already
        # checks the upper bound. Check the Scheme type and exact nonnegative
        # index before reaching it. Preserve the checked fallback for
        # foreign objects and subclasses with their own indexing behavior.
        if type(index) is int and index >= 0:
            if type(vector) is NumericVector and vector.kind is kind and kind.tag != "u8":
                data = vector._data
                if kind.tag[0] == "c":
                    at = index * 2
                    return complex(data[at], data[at + 1])
                return data[index]
            if type(vector) is bytearray and kind.tag == "u8":
                return vector[index]
        return kind.check(vector)[_index(vector, index)]

    def set(self, vector, index, value):
        kind = self.kind
        value = kind.check_element(value)
        if type(index) is int and index >= 0:
            if type(vector) is NumericVector and vector.kind is kind and kind.tag != "u8":
                data = vector._data
                if kind.tag[0] == "c":
                    at = index * 2
                    data[at] = value.real
                    data[at + 1] = value.imag
                else:
                    data[index] = value
                return
            if type(vector) is bytearray and kind.tag == "u8":
                vector[index] = value
                return
        kind.check(vector)[_index(vector, index)] = value

    def copy(self, vector, start=0, end=None, *, reverse=False):
        start, end = _bounds(self.kind.check(vector), start, end)
        part = vector[start:end]
        if not reverse:
            return part
        data = _packed_storage(self.kind, part)
        if _packed_storage(self.kind, vector) is not None and data is not None:
            _reverse_storage(data, 2 if self.kind.is_complex else 1)
            return part
        return part[::-1]

    def unfold(self, proc, size, seed, *, right=False):
        return _unfold(self.kind, proc, self.make(size), 0, size, seed, right)

    def unfold_into(self, proc, vector, start, end, seed, *, right=False):
        return _unfold(
            self.kind, proc, self.kind.check(vector), start, end, seed, right
        )

    def append(self, *vectors):
        kind = self.kind
        parts = [_packed_storage(kind, vector) for vector in vectors]
        if all(part is not None for part in parts):
            result = bytearray() if kind.tag == "u8" else array(kind.code)
            for part in parts:
                result.extend(part)
            return result if kind.tag == "u8" else NumericVector(kind, result)
        return kind.pack(chain.from_iterable(map(kind.check, vectors)))

    def concatenate(self, vectors):
        return self.append(*_list_items(vectors))

    def append_subvectors(self, *args):
        if len(args) % 3:
            raise TypeError("vector-append-subvectors takes vector/start/end triples")
        return self.append(
            *(self.copy(*args[i : i + 3]) for i in range(0, len(args), 3))
        )

    def empty(self, vector):
        return self.length(vector) == 0

    def equal(self, *vectors):
        checked = [self.kind.check(vector) for vector in vectors]
        return all(
            len(left) == len(right) and all(a == b for a, b in zip(left, right))
            for left, right in zip(checked, checked[1:])
        )

    def part(self, vector, n, *, right=False, drop=False):
        length = self.length(vector)
        _bounds(vector, 0, n)
        cut = length - n if right else n
        return vector[cut:] if drop != right else vector[:cut]

    def segment(self, vector, n):
        length = self.length(vector)
        if not _nonnegative(n):
            raise ValueError("vector-segment requires a positive segment size")
        return _scheme_list(vector[i : i + n] for i in range(0, length, n))

    def _rows(self, vector, more, *, right=False, equal_lengths=False):
        vectors = [self.kind.check(v) for v in (vector, *more)]
        if not right:
            return zip(*vectors)
        length = min(map(len, vectors))
        if equal_lengths and any(len(v) != length for v in vectors):
            raise ValueError("vectors must have the same length for rightward search")
        return (tuple(v[i] for v in vectors) for i in reversed(range(length)))

    def fold(self, proc, state, vector, *more, right=False):
        for row in self._rows(vector, more, right=right):
            state = proc(state, *row)
        return state

    def map(self, proc, vector, *more):
        return self.kind.pack(proc(*row) for row in self._rows(vector, more))

    def map_into(self, proc, vector, *more):
        for index, row in enumerate(self._rows(vector, more)):
            self.set(vector, index, proc(*row))

    def for_each(self, proc, vector, *more):
        for row in self._rows(vector, more):
            proc(*row)

    def count(self, proc, vector, *more):
        return sum(proc(*row) is not False for row in self._rows(vector, more))

    def cumulate(self, proc, state, vector):
        def partial_results():
            result = state
            for item in self.kind.check(vector):
                result = proc(result, item)
                yield result

        return self.kind.pack(partial_results())

    def part_while(self, pred, vector, *, right=False, drop=False):
        self.kind.check(vector)
        n = 0
        for item in reversed(vector) if right else vector:
            if pred(item) is False:
                break
            n += 1
        return self.part(vector, n, right=right, drop=drop)

    def index(self, pred, vector, *more, right=False, skip=False):
        rows = self._rows(vector, more, right=right, equal_lengths=right)
        for index, row in enumerate(rows):
            if (pred(*row) is False) == skip:
                return len(vector) - 1 - index if right else index
        return False

    def any(self, pred, vector, *more):
        # SRFI 160 explicitly specifies #t for an empty input.
        result = self.empty(vector)
        for row in self._rows(vector, more):
            result = pred(*row)
            if result is not False:
                return result
        return result

    def every(self, pred, vector, *more):
        result = True
        for row in self._rows(vector, more):
            result = pred(*row)
            if result is False:
                break
        return result

    def partition(self, pred, vector):
        yes, no = [], []
        for item in self.kind.check(vector):
            (no if pred(item) is False else yes).append(item)
        return values(self.kind.pack(chain(yes, no)), len(yes))

    def select(self, pred, vector, *, remove=False):
        return self.kind.pack(
            item for item in self.kind.check(vector) if (pred(item) is False) == remove
        )

    def swap(self, vector, i, j):
        self.ref(vector, i)
        self.ref(vector, j)
        vector[i], vector[j] = vector[j], vector[i]

    def fill(self, vector, fill, start=0, end=None):
        kind = self.kind
        kind.check_element(fill)
        start, end = _bounds(kind.check(vector), start, end)
        if start == end:
            return
        data = _packed_storage(kind, vector)
        if data is not None and type(fill) in (int, float, complex):
            width = 2 if kind.is_complex else 1
            unit = _packed_storage(kind, kind.pack((fill,)))
            # Bound the temporary allocation independently of vector length.
            block = unit * min(end - start, 65536)
            stop = end * width
            for offset in range(start * width, stop, len(block)):
                count = min(len(block), stop - offset)
                memoryview(data)[offset:offset + count] = (
                    block if count == len(block) else block[:count]
                )
            return
        for index in range(start, end):
            vector[index] = fill

    def reverse(self, vector, start=0, end=None):
        kind = self.kind
        start, end = _bounds(kind.check(vector), start, end)
        if end - start < 2:
            return
        data = _packed_storage(kind, vector)
        if data is not None:
            width = 2 if kind.is_complex else 1
            if start == 0 and end * width == len(data):
                _reverse_storage(data, width)
            else:
                first, last = start * width, end * width
                part = data[first:last]
                _reverse_storage(part, width)
                memoryview(data)[first:last] = part
            return
        for i in range((end - start) // 2):
            left, right = start + i, end - i - 1
            vector[left], vector[right] = vector[right], vector[left]

    def copy_into(self, target, at, source, start=0, end=None, *, reverse=False):
        source = self.copy(source, start, end, reverse=reverse)
        kind = self.kind
        _bounds(kind.check(target), at, _nonnegative(at) + len(source))
        target_data = _packed_storage(kind, target)
        source_data = _packed_storage(kind, source)
        if target_data is not None and source_data is not None:
            # The source is an independent snapshot, so even overlapping
            # copies are safe. A memoryview assignment cannot resize storage,
            # including for empty copies while another view is exported.
            width = 2 if kind.is_complex else 1
            first = at * width
            memoryview(target_data)[first:first + len(source_data)] = source_data
            return
        for index, item in enumerate(source, at):
            target[index] = item

    def to_list(self, vector, start=0, end=None, *, reverse=False):
        part = self.copy(vector, start, end)
        return _scheme_list(reversed(part) if reverse else part)

    def from_list(self, sequence, *, reverse=False):
        items = _list_items(sequence)
        return self.kind.pack(reversed(items) if reverse else items)

    def to_vector(self, vector, start=0, end=None):
        return list(self.copy(vector, start, end))

    def from_vector(self, vector, start=0, end=None):
        if not isinstance(vector, list):
            raise TypeError("expected a heterogeneous vector")
        start, end = _bounds(vector, start, end)
        # An exact list slice is a new, privately owned snapshot. A list
        # subclass could return a different kind of iterable from slicing.
        return self.kind.pack(vector[start:end], stable=type(vector) is list)

    def generator(self, vector):
        items = iter(self.kind.check(vector))
        return lambda: next(items, ports.EOF)

    def write(self, vector, port=None):
        ports.write_string(printer.write_string(self.kind.check(vector)), port)

    def less(self, left, right):
        lengths = self.length(left), self.length(right)
        if lengths[0] != lengths[1]:
            return lengths[0] < lengths[1]
        for a, b in zip(left, right):
            # Compare real and imaginary components separately. NaNs sort
            # before all other values, and signed zeroes compare alike.
            if self.kind.code in ("f", "d"):
                a = (_real_key(a.real), _real_key(a.imag))
                b = (_real_key(b.real), _real_key(b.imag))
            if a != b:
                return a < b
        return False

    def hash(self, vector):
        total = sum(
            item.real for item in self.copy(vector, 0, min(self.length(vector), 256))
        )
        return abs(math.floor(total)) if math.isfinite(total) else 0

    def equivalent(self, left, right):
        # A comparator's equivalence relation must also be reflexive on NaNs.
        if self.kind.code in ("f", "d"):
            return not self.less(left, right) and not self.less(right, left)
        return self.equal(left, right)

    def base_exports(self):
        return {
            "@?": self.kind.accepts,
            "@vector?": self.kind.matches,
            "make-@vector": self.make,
            "@vector": self.vector,
            "@vector-length": self.length,
            "@vector-ref": self.ref,
            "@vector-set!": self.set,
            "@vector->list": self.to_list,
            "list->@vector": self.from_list,
        }

    def exports(self, make_comparator):
        return {
            **self.base_exports(),
            "@vector-unfold": self.unfold,
            "@vector-unfold-right": partial(self.unfold, right=True),
            "@vector-copy": self.copy,
            "@vector-reverse-copy": partial(self.copy, reverse=True),
            "@vector-append": self.append,
            "@vector-concatenate": self.concatenate,
            "@vector-append-subvectors": self.append_subvectors,
            "@vector-empty?": self.empty,
            "@vector=": self.equal,
            "@vector-take": self.part,
            "@vector-take-right": partial(self.part, right=True),
            "@vector-drop": partial(self.part, drop=True),
            "@vector-drop-right": partial(self.part, drop=True, right=True),
            "@vector-segment": self.segment,
            "@vector-fold": self.fold,
            "@vector-fold-right": partial(self.fold, right=True),
            "@vector-map": self.map,
            "@vector-map!": self.map_into,
            "@vector-for-each": self.for_each,
            "@vector-count": self.count,
            "@vector-cumulate": self.cumulate,
            "@vector-take-while": self.part_while,
            "@vector-take-while-right": partial(self.part_while, right=True),
            "@vector-drop-while": partial(self.part_while, drop=True),
            "@vector-drop-while-right": partial(self.part_while, drop=True, right=True),
            "@vector-index": self.index,
            "@vector-index-right": partial(self.index, right=True),
            "@vector-skip": partial(self.index, skip=True),
            "@vector-skip-right": partial(self.index, right=True, skip=True),
            "@vector-any": self.any,
            "@vector-every": self.every,
            "@vector-partition": self.partition,
            "@vector-filter": self.select,
            "@vector-remove": partial(self.select, remove=True),
            "@vector-swap!": self.swap,
            "@vector-fill!": self.fill,
            "@vector-reverse!": self.reverse,
            "@vector-copy!": self.copy_into,
            "@vector-reverse-copy!": partial(self.copy_into, reverse=True),
            "@vector-unfold!": self.unfold_into,
            "@vector-unfold-right!": partial(self.unfold_into, right=True),
            "reverse-@vector->list": partial(self.to_list, reverse=True),
            "reverse-list->@vector": partial(self.from_list, reverse=True),
            "@vector->vector": self.to_vector,
            "vector->@vector": self.from_vector,
            "make-@vector-generator": self.generator,
            "@vector-comparator": make_comparator(
                self.kind.matches, self.equivalent, self.less, self.hash
            ),
            "write-@vector": self.write,
        }


def _real_key(value):
    return (0, 0) if math.isnan(value) else (1, value)


# Keep the checked scalar callables canonical across the base and type-specific
# libraries. A compiler guard can then recognize the exact procedure at run
# time, without treating arbitrary bound methods (or their names) as intrinsics.
# Each method owner is immutable, so the identity also fixes its element type.
_SCALAR_OPERATIONS = {
    kind.tag: {
        "@vector-ref": library.ref,
        "@vector-set!": library.set,
        "@vector-length": library.length,
    }
    for kind in _TYPES.values()
    for library in (VectorLibrary(kind),)
}


def bind_operations(env, tag, make_comparator=None):
    """Install Scheme bindings, expanding the spec's @ names for each type."""
    exports = {}
    for kind in _TYPES.values() if tag == "base" else (_TYPES[tag],):
        library = VectorLibrary(kind)
        operations = (
            library.base_exports()
            if tag == "base"
            else library.exports(make_comparator)
        )
        operations.update(_SCALAR_OPERATIONS[kind.tag])
        exports.update(
            (name.replace("@", kind.tag), proc) for name, proc in operations.items()
        )
    env.update((names.munge(name), proc) for name, proc in exports.items())
