"""Mutable Scheme strings at Python boundaries."""

import os
import unittest
from copy import copy

from ocotillo.runtime.string_runtime import string_fill_bang, string_set_bang
from ocotillo.runtime.text import Character, MutableString


class MutableStringTests(unittest.TestCase):
    def test_native_text_reused_until_write(self):
        initial = "dir/λ.txt"
        value = MutableString(initial)
        self.assertIs(value.data, initial)
        string_set_bang(value, 4, Character("😀"))
        snapshot = os.fspath(value)
        self.assertEqual(snapshot, "dir/😀.txt")
        self.assertIs(str(value), snapshot)
        string_fill_bang(value, Character("x"), 0, 3)
        self.assertEqual(str(value), "xxx/😀.txt")
        self.assertEqual(snapshot, "dir/😀.txt")
        string_fill_bang(value, Character("λ"))
        self.assertEqual(os.fspath(value), "λ" * len(initial))

    def test_shallow_copy_after_edit(self):
        value = MutableString("abc")
        string_set_bang(value, 0, Character("A"))
        other = copy(value)
        string_set_bang(value, 1, Character("B"))
        string_set_bang(other, 2, Character("C"))
        self.assertEqual(str(value), "ABc")
        self.assertEqual(str(other), "AbC")
