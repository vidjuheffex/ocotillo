"""Bulk SRFI 160 storage operations, ranges, aliasing, and buffers."""

from array import array
import random
import struct
import unittest

from ocotillo.runtime import srfi160_runtime as rt


def samples(tag, size):
    if tag[0] == "c":
        return [complex(i % 127, -(i % 101)) for i in range(size)]
    if tag[0] == "f":
        return [float(i % 127) + 0.5 for i in range(size)]
    return [i % 127 for i in range(size)]


class NumericVectorBulkTests(unittest.TestCase):
    def test_randomized_ranges_and_overlapping_copies_all_types(self):
        rng = random.Random(160)
        for tag, kind in rt._TYPES.items():
            library = rt.VectorLibrary(kind)
            fill = samples(tag, 3)[2]
            for size in (0, 1, 2, 3, 16, 47):
                items = samples(tag, size)
                for _ in range(25):
                    start = rng.randrange(size + 1)
                    end = rng.randrange(start, size + 1)
                    at = rng.randrange(size - (end - start) + 1)
                    with self.subTest(tag=tag, size=size, start=start, end=end, at=at):
                        for op in ("fill", "reverse", "copy", "reverse_copy"):
                            expected = items.copy()
                            vector = kind.pack(items)
                            with memoryview(vector) as view:
                                if op == "fill":
                                    expected[start:end] = [fill] * (end - start)
                                    library.fill(vector, fill, start, end)
                                elif op == "reverse":
                                    expected[start:end] = items[start:end][::-1]
                                    library.reverse(vector, start, end)
                                else:
                                    reverse = op == "reverse_copy"
                                    part = items[start:end]
                                    expected[at:at + len(part)] = part[::-1] if reverse else part
                                    library.copy_into(vector, at, vector, start, end, reverse=reverse)
                                self.assertEqual(list(vector), expected)
                                self.assertEqual(len(vector), size)
                                self.assertEqual(
                                    view.tobytes(), memoryview(kind.pack(expected)).tobytes()
                                )
                        vector = kind.pack(items)
                        for reverse in (False, True):
                            copied = library.copy(vector, start, end, reverse=reverse)
                            self.assertTrue(kind.matches(copied))
                            self.assertIsNot(copied, vector)
                            part = items[start:end]
                            self.assertEqual(list(copied), part[::-1] if reverse else part)
                        joined = library.append(vector, vector)
                        self.assertEqual(list(joined), items * 2)
                        self.assertTrue(kind.matches(joined))
                        self.assertEqual(list(library.append()), [])
                        if items:
                            library.set(joined, 0, fill)
                            self.assertEqual(list(vector), items)

    def test_large_chunked_fill_with_live_buffer(self):
        for tag, kind in rt._TYPES.items():
            with self.subTest(tag=tag):
                items = samples(tag, 131077)
                vector = kind.pack(items)
                library = rt.VectorLibrary(kind)
                with memoryview(vector) as view:
                    library.fill(vector, items[2], 1, len(items) - 1)
                    expected = [items[0]] + [items[2]] * (len(items) - 2) + [items[-1]]
                    self.assertEqual(list(vector), expected)
                    self.assertEqual(view.tobytes(), memoryview(kind.pack(expected)).tobytes())

    def test_errors_leave_target_unchanged(self):
        for tag, kind in rt._TYPES.items():
            with self.subTest(tag=tag):
                items = samples(tag, 4)
                vector = kind.pack(items)
                library = rt.VectorLibrary(kind)
                for operation, error in (
                    (lambda: library.fill(vector, True), TypeError),
                    (lambda: library.fill(vector, items[0], -1), ValueError),
                    (lambda: library.reverse(vector, 3, 2), IndexError),
                    (lambda: library.reverse(vector, 0, 5), IndexError),
                    (lambda: library.copy_into(vector, 4, vector, 0, 1), IndexError),
                    (lambda: library.copy_into(vector, 0, vector, 0, 5), IndexError),
                    (lambda: library.copy_into(vector, 0, [1, 2]), TypeError),
                    (lambda: library.append(vector, [1, 2]), TypeError),
                ):
                    with self.assertRaises(error):
                        operation()
                    self.assertEqual(list(vector), items)

    def test_native_operations_preserve_float_and_complex_storage_bytes(self):
        for tag in ("f32", "f64", "c64", "c128"):
            with self.subTest(tag=tag):
                kind = rt._TYPES[tag]
                width = 2 if kind.is_complex else 1
                code, bits = ("I", 32) if kind.code == "f" else ("Q", 64)
                nan = 0x7FC01234 if bits == 32 else 0x7FF8000000001234
                raw = struct.pack("=" + code * 4, 1 << (bits - 1), nan, 0, nan + 1)
                storage = array(kind.code)
                storage.frombytes(raw)
                vector = rt.NumericVector(kind, storage)
                library = rt.VectorLibrary(kind)
                item_bytes = storage.itemsize * width
                items = [raw[i:i + item_bytes] for i in range(0, len(raw), item_bytes)]
                reversed_bytes = b"".join(reversed(items))
                self.assertEqual(
                    memoryview(library.copy(vector, reverse=True)).tobytes(), reversed_bytes
                )
                self.assertEqual(memoryview(library.append(vector, vector)).tobytes(), raw * 2)
                target = library.make(len(vector))
                library.copy_into(target, 0, vector)
                self.assertEqual(memoryview(target).tobytes(), raw)
                with memoryview(vector) as view:
                    library.reverse(vector)
                    self.assertEqual(view.tobytes(), reversed_bytes)
                    library.reverse(vector)
                    self.assertEqual(view.tobytes(), raw)
                    library.copy_into(vector, 0, vector, reverse=True)
                    self.assertEqual(view.tobytes(), reversed_bytes)

    def test_foreign_subclass_keeps_checked_mutation(self):
        kind = rt._TYPES["f64"]
        calls = []

        class ForeignVector(rt.NumericVector):
            def __setitem__(self, index, item):
                calls.append(index)
                super().__setitem__(index, item)

        vector = ForeignVector(kind, array("d", [1.0, 2.0, 3.0]))
        library = rt.VectorLibrary(kind)
        library.fill(vector, 4.0, 0, 2)
        self.assertEqual(calls, [0, 1])
        self.assertEqual(list(vector), [4.0, 4.0, 3.0])
        calls.clear()
        library.reverse(vector)
        self.assertEqual(calls, [0, 2])
        self.assertEqual(list(vector), [3.0, 4.0, 4.0])
        calls.clear()
        library.copy_into(vector, 1, library.vector(8.0, 9.0))
        self.assertEqual(calls, [1, 2])
        self.assertEqual(list(vector), [3.0, 8.0, 9.0])


if __name__ == "__main__":
    unittest.main()
