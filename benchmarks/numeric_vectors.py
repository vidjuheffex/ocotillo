"""Opt-in CPU-time benchmark of public SRFI 160 scalar and bulk operations."""

import argparse
from array import array
from operator import getitem, setitem
from pathlib import Path
import platform
from statistics import median
import sys
from time import process_time


CODES = {
    "s8": "b", "u8": "B", "s16": "h", "u16": "H",
    "s32": "i", "u32": "I", "s64": "q", "u64": "Q",
    "f32": "f", "f64": "d", "c64": "f", "c128": "d",
}


def samples(tag, size):
    if tag[0] == "c":
        return [complex(i % 127, 0.5) for i in range(size)]
    if tag[0] == "f":
        return [float(i % 127) + 0.5 for i in range(size)]
    return [i % 127 for i in range(size)]


def measure(operation, trials):
    operation()
    times = []
    for _ in range(trials):
        start = process_time()
        operation()
        times.append((process_time() - start) * 1000)
    return median(times)


def exercise(ref, setter, pack, data, trials):
    packed = pack(data)
    assert ref(packed, len(data) - 1) == data[-1]
    setter(packed, 0, data[-1])
    assert ref(packed, 0) == data[-1]

    def read():
        for i in range(len(data)):
            ref(packed, i)

    def write():
        for i, value in enumerate(data):
            setter(packed, i, value)

    def construct():
        pack(data)

    return tuple(measure(op, trials) for op in (read, write, construct))


def exercise_bulk(exports, tag, data, trials):
    name = f"{tag}vector"
    pack = exports[f"vector->{name}"]
    fill = exports[f"{name}-fill!"]
    copy_into = exports[f"{name}-copy!"]
    reverse = exports[f"{name}-reverse!"]
    reverse_copy = exports[f"{name}-reverse-copy"]
    append = exports[f"{name}-append"]
    source, target, reversed_vector = (pack(data) for _ in range(3))
    fill_value = data[-1]
    fill(target, fill_value)
    assert list(target) == [fill_value] * len(data)
    copy_into(target, 0, source)
    assert list(target) == data
    reverse(reversed_vector)
    assert list(reversed_vector) == data[::-1]
    assert list(reverse_copy(source)) == data[::-1]
    assert list(append(source, target)) == data + data

    operations = (
        lambda: fill(target, fill_value),
        lambda: copy_into(target, 0, source),
        lambda: reverse(reversed_vector),
        lambda: reverse_copy(source),
        lambda: append(source, source),
    )
    return tuple(measure(op, trials) for op in operations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--types", nargs="+", choices=tuple(CODES),
                        default=["f32", "f64", "u32", "u8", "c128"])
    parser.add_argument("--size", type=int, default=326700)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--bulk", action="store_true", help="measure packed bulk operations")
    args = parser.parse_args()
    if args.size < 1 or args.trials < 1:
        parser.error("size and trials must be positive")
    checkout = args.checkout.resolve()
    sys.path.insert(0, str(checkout))
    import ocotillo
    from ocotillo import libraries

    module_path = Path(ocotillo.__file__).resolve()
    if not module_path.is_relative_to(checkout):
        parser.error(f"Ocotillo imported from unexpected location: {module_path}")
    print(f"Ocotillo {ocotillo.__version__}: {module_path}")
    print(f"Python {platform.python_version()}, {platform.platform()}")
    print(f"{args.size:,} elements; median of {args.trials} CPU-time trials (ms)")
    if args.bulk:
        print(f"{'Type':<8} {'Fill':>10} {'Copy!':>10} {'Reverse!':>10} "
              f"{'Rev-copy':>10} {'Append':>10}")
    else:
        print(f"{'Type':<8} {'Path':<10} {'Read':>10} {'Write':>10} {'Pack':>10}")
    for tag in args.types:
        data = samples(tag, args.size)
        exports = libraries.load(("srfi", 160, tag)).__scheme_exports__
        if args.bulk:
            bulk = exercise_bulk(exports, tag, data, args.trials)
            print(f"{tag:<8}" + "".join(f"{ms:10.3f}" for ms in bulk))
            continue
        name = f"{tag}vector"
        operations = (
            exports[f"{name}-ref"],
            exports[f"{name}-set!"],
            exports[f"vector->{name}"],
        )
        checked = exercise(*operations, data, args.trials)
        print(f"{tag:<8} {'SRFI 160':<10}" + "".join(f"{ms:10.2f}" for ms in checked))
        if tag[0] != "c":
            # Native storage has no Scheme-level validation. For complex
            # vectors a raw component subscript is not equivalent.
            pack = bytearray if tag == "u8" else lambda values: array(CODES[tag], values)
            native = exercise(getitem, setitem, pack, data, args.trials)
            print(f"{tag:<8} {'native':<10}" + "".join(f"{ms:10.2f}" for ms in native))


if __name__ == "__main__":
    main()
