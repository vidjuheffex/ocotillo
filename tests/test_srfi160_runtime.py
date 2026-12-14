"""Regression checks for the SRFI 160 checked scalar and packing paths."""

from array import array
import unittest

from ocotillo.runtime import srfi160_runtime as rt


class NumericVectorAccessTests(unittest.TestCase):
    def test_checked_scalar_operations_all_types(self):
        for tag, kind in rt._TYPES.items():
            category = tag[0]
            if category == "c":
                samples = (complex(-0.0, 1.5), 2.25 + 3.25j)
                invalid = (True, 2, "2")
            elif category == "f":
                samples = (-0.0, 1.25)
                invalid = (True, 2, 2 + 1j, "2")
            else:
                bits = int(tag[1:])
                low, high = (-(2 ** (bits - 1)), 2 ** (bits - 1)) if category == "s" else (0, 2 ** bits)
                samples = (low, high - 1)
                invalid = (True, 2.0, low - 1, high)
            with self.subTest(tag=tag):
                library = rt.VectorLibrary(kind)
                vector = library.vector(*samples)
                self.assertEqual(library.length(vector), 2)
                self.assertEqual(library.length(library.vector()), 0)
                for index, expected in enumerate(samples):
                    self.assertEqual(library.ref(vector, index), expected)
                for index, error in ((-1, ValueError), (True, ValueError),
                                     (1.0, ValueError), (2, IndexError),
                                     (2 ** 100, IndexError)):
                    with self.assertRaises(error):
                        library.ref(vector, index)
                    with self.assertRaises(error):
                        library.set(vector, index, samples[0])
                for value in invalid:
                    with self.assertRaises(TypeError):
                        library.set(vector, 0, value)
                    with self.assertRaises(TypeError):
                        library.vector(samples[0], value)
                    with self.assertRaises(TypeError):
                        library.from_vector([samples[0], value])
                    with self.assertRaises(TypeError):
                        kind.pack(iter((samples[0], value)))
                self.assertEqual(list(vector), list(samples))
                for other in ([], array(kind.code), *(
                    rt.from_elements(other_tag, ())
                    for other_tag in rt._TYPES if other_tag != tag
                )):
                    with self.assertRaises(TypeError):
                        library.ref(other, 0)
                    with self.assertRaises(TypeError):
                        library.set(other, 0, samples[0])
                    with self.assertRaises(TypeError):
                        library.length(other)
                library.set(vector, 0, samples[1])
                self.assertEqual(library.ref(vector, 0), samples[1])
                source = [samples[0], *samples, samples[0]]
                restored = library.from_vector(source, 1, 3)
                self.assertEqual(list(restored), list(samples))
                library.set(restored, 0, samples[1])
                self.assertEqual(source[1], samples[0])
                self.assertEqual(
                    memoryview(library.from_vector(source, 1, 3)).tobytes(),
                    memoryview(kind.pack(iter(samples))).tobytes(),
                )

    def test_one_shot_iterable_stops_at_invalid_element(self):
        consumed = []

        def elements():
            for value in (1.0, True, 3.0):
                consumed.append(value)
                yield value

        with self.assertRaises(TypeError):
            rt.from_elements("f64", elements())
        self.assertEqual(consumed, [1.0, True])

    def test_subclasses_keep_checked_fallback(self):
        kind = rt._TYPES["f64"]
        calls = []

        class ForeignVector(rt.NumericVector):
            def __getitem__(self, index):
                calls.append(("read", index))
                return super().__getitem__(index)

            def __setitem__(self, index, item):
                calls.append(("write", index))
                super().__setitem__(index, item)

        library = rt.VectorLibrary(kind)
        vector = ForeignVector(kind, array("d", [1.0, 2.0]))
        self.assertEqual(library.ref(vector, 1), 2.0)
        library.set(vector, 0, 3.0)
        self.assertEqual(calls, [("read", 1), ("write", 0)])
        with self.assertRaises(ValueError):
            library.ref(vector, -1)
        with self.assertRaises(IndexError):
            library.set(vector, 2, 3.0)
        self.assertEqual(calls, [("read", 1), ("write", 0)])

    def test_u8_is_bytearray_not_a_numeric_wrapper(self):
        kind = rt._TYPES["u8"]
        library = rt.VectorLibrary(kind)
        wrapped = rt.NumericVector(kind, array("B", [1]))
        self.assertFalse(kind.matches(wrapped))
        with self.assertRaises(TypeError):
            library.ref(wrapped, 0)
        with self.assertRaises(TypeError):
            library.set(wrapped, 0, 2)
        with self.assertRaises(TypeError):
            library.length(wrapped)


if __name__ == "__main__":
    unittest.main()
