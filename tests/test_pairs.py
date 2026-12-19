"""Regression tests for Scheme list construction at Python boundaries."""

import unittest

from ocotillo.runtime.pairs import Pair, null_q, py_to_list, reverse, scheme_append


class PairTests(unittest.TestCase):
    def test_iterable_order_and_tail_identity(self):
        class CustomList(list):
            def __iter__(self):
                return iter((1, 2, 3))

        tail = object()
        for items in ([1, 2, 3], (1, 2, 3), range(1, 4), iter([1, 2, 3]), CustomList()):
            with self.subTest(source=type(items)):
                result = py_to_list(items, tail)
                self.assertEqual([result.car, result.cdr.car, result.cdr.cdr.car], [1, 2, 3])
                self.assertIs(result.cdr.cdr.cdr, tail)
        self.assertIs(py_to_list(iter(()), tail), tail)

    def test_null_preserves_python_equality(self):
        class EmptyTuple(tuple):
            pass

        self.assertTrue(null_q(EmptyTuple()))
        self.assertFalse(null_q((1,)))
        self.assertFalse(null_q(Pair(1, ())))

    def test_cycle_detection(self):
        for prefix, period in ((0, 1), (0, 2), (1, 2), (32, 7), (101, 64)):
            with self.subTest(prefix=prefix, period=period):
                cells = [Pair(i, ()) for i in range(prefix + period)]
                for left, right in zip(cells, cells[1:]):
                    left.cdr = right
                cells[-1].cdr = cells[prefix]
                with self.assertRaisesRegex(ValueError, "circular list"):
                    reverse(cells[0])
                with self.assertRaisesRegex(ValueError, "circular list"):
                    scheme_append((), cells[0], ())
                self.assertIs(cells[-1].cdr, cells[prefix])
