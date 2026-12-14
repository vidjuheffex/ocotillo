"""Host serialization regression tests for SRFI 160 packed vectors."""

from concurrent.futures import ProcessPoolExecutor
import copy
import multiprocessing
import pickle
import unittest
from unittest.mock import patch

from ocotillo.runtime import srfi160_runtime as rt


SAMPLES = {
    "s8": (-128, 127),
    "u8": (0, 255),
    "s16": (-32768, 32767),
    "u16": (0, 65535),
    "s32": (-(2**31), 2**31 - 1),
    "u32": (0, 2**32 - 1),
    "s64": (-(2**63), 2**63 - 1),
    "u64": (0, 2**64 - 1),
    "f32": (-0.0, 1.25),
    "f64": (-0.0, 1.25),
    "c64": (complex(-0.0, 2.5), complex(3.5, -4.25)),
    "c128": (complex(-0.0, 2.5), complex(3.5, -4.25)),
}


def _worker_round_trip(items):
    """Run checked operations in a freshly spawned Python interpreter."""
    for tag, vector in items:
        library = rt.VectorLibrary(rt._TYPES[tag])
        last = library.ref(vector, 1)
        library.set(vector, 0, last)
    return items


class NumericVectorSerializationTests(unittest.TestCase):
    def assert_vector(self, tag, original, restored):
        kind = rt._TYPES[tag]
        self.assertIsNot(original, restored)
        self.assertTrue(kind.matches(restored))
        if tag != "u8":
            self.assertIs(restored.kind, kind)
            self.assertIsNot(original._data, restored._data)
        # Compare storage bytes, including signs of zero and both complex
        # components, without relying on numeric equality or repr.
        self.assertEqual(
            memoryview(original).tobytes(), memoryview(restored).tobytes()
        )
        library = rt.VectorLibrary(kind)
        self.assertEqual(library.length(restored), len(original))
        for index, item in enumerate(original):
            self.assertEqual(library.ref(restored, index), item)
        for other_tag, other_kind in rt._TYPES.items():
            self.assertEqual(other_kind.matches(restored), tag == other_tag)
        if len(original):
            library.set(restored, 0, original[1])
            self.assertEqual(library.ref(restored, 0), original[1])
            self.assertEqual(list(original), list(SAMPLES[tag]))

    def test_all_types_and_pickle_protocols(self):
        for tag, samples in SAMPLES.items():
            for elements in (samples, ()):
                original = rt.from_elements(tag, elements)
                for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
                    with self.subTest(tag=tag, empty=not elements, protocol=protocol):
                        restored = pickle.loads(pickle.dumps(original, protocol))
                        self.assert_vector(tag, original, restored)

    def test_previous_default_slot_state(self):
        for tag, samples in SAMPLES.items():
            if tag == "u8":
                continue  # bytearray has always used its own pickle protocol.
            original = rt.from_elements(tag, samples)
            for protocol in range(2, pickle.HIGHEST_PROTOCOL + 1):
                with self.subTest(tag=tag, protocol=protocol):
                    # Recreate the pre-fix default pickle rather than invoking
                    # the new serializer. Older slot pickles use protocol 2+.
                    with patch.object(rt.NumericVector, "__getstate__", object.__getstate__):
                        payload = pickle.dumps(original, protocol)
                    self.assert_vector(tag, original, pickle.loads(payload))

    def test_deepcopy_and_nested_aliases(self):
        for tag, samples in SAMPLES.items():
            with self.subTest(tag=tag):
                original = rt.from_elements(tag, samples)
                self.assert_vector(tag, original, copy.deepcopy(original))
                restored = pickle.loads(pickle.dumps([original, {"alias": original}]))
                self.assertIs(restored[0], restored[1]["alias"])
                self.assert_vector(tag, original, restored[0])

    def test_spawned_process_round_trip(self):
        items = [(tag, rt.from_elements(tag, samples)) for tag, samples in SAMPLES.items()]
        with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool:
            restored = pool.submit(_worker_round_trip, items).result(timeout=60)
        self.assertEqual([tag for tag, _ in restored], list(SAMPLES))
        for tag, vector in restored:
            with self.subTest(tag=tag):
                self.assertTrue(rt._TYPES[tag].matches(vector))
                self.assertEqual(list(vector), [SAMPLES[tag][1]] * 2)
        for tag, original in items:
            self.assertEqual(list(original), list(SAMPLES[tag]))


if __name__ == "__main__":
    unittest.main()
