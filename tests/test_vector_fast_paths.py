"""Compiler regressions for guarded vector accesses and checked fallbacks."""

from array import array
import unittest

from ocotillo import libraries
from ocotillo.lang.module import Session
from ocotillo.runtime import srfi160_runtime as rt


class VectorFastPathTests(unittest.TestCase):
    def compile(self, source):
        session = Session({"__name__": "vector_fast_paths"})
        python = session.run("(import (scheme base))\n" + source)
        return session.env, python

    def test_all_numeric_types_and_facades(self):
        for tag, kind in rt._TYPES.items():
            name = f"{tag}vector"
            with self.subTest(tag=tag):
                source = f"""
                    (import (rename (scheme vector {tag})
                                    ({name}-ref read)
                                    ({name}-set! write)
                                    ({name}-length size)))
                    (define (get v i) (read v i))
                    (define (literal v) (read v 0))
                    (define (set v i x) (write v i x) v)
                    (define (set-result v i x) (write v i x))
                    (define (length v) (size v))
                """
                env, python = self.compile(source)
                storage = "v" if tag == "u8" else "v._data"
                if tag[0] == "c":
                    self.assertNotIn(f"{storage}[i]", python)
                    self.assertIn(f"len({storage}) // 2", python)
                else:
                    self.assertIn(f"{storage}[i]", python)
                    self.assertIn(f"{storage}[i] = x", python)
                    self.assertIn(f"{storage}[0]", python)
                exports = libraries.load(("srfi", 160, tag)).__scheme_exports__
                base = libraries.load(("srfi", 160, "base")).__scheme_exports__
                for op in ("ref", "set!", "length"):
                    self.assertIs(exports[f"{name}-{op}"], base[f"{name}-{op}"])
                x = 1.5 if tag[0] in "fc" else 1
                y = 2.5 if tag[0] in "fc" else 2
                vec = exports[name](x, y)
                self.assertEqual(env["get"](vec, 1), y)
                self.assertEqual(env["literal"](vec), x)
                self.assertEqual(env["length"](vec), 2)
                self.assertIs(env["set"](vec, 0, y), vec)
                self.assertIsNone(env["set__result"](vec, 1, x))
                self.assertEqual(list(vec), [y, x])
                for idx, exc in ((-1, ValueError), (True, ValueError),
                                 (1.0, ValueError), (2, IndexError), (2**100, IndexError)):
                    with self.assertRaises(exc):
                        env["get"](vec, idx)
                    with self.assertRaises(exc):
                        env["set"](vec, idx, y)
                for invalid in (True, "bad", 1 if tag[0] in "fc" else 1.0):
                    with self.assertRaises(TypeError):
                        env["set"](vec, 0, invalid)
                    self.assertEqual(list(vec), [y, x])
                if tag[0] in "su":
                    low, high = rt._INTEGER_RANGES[tag]
                    for invalid in (low - 1, high):
                        with self.assertRaises(TypeError):
                            env["set"](vec, 0, invalid)
                        self.assertEqual(list(vec), [y, x])
                    env["set"](vec, 0, low)
                    env["set"](vec, 1, high - 1)
                    self.assertEqual(list(vec), [low, high - 1])
                with self.assertRaises(TypeError):
                    env["get"]([x, y], 0)
                with self.assertRaises(TypeError):
                    env["set"]([x, y], 0, y)
                with self.assertRaises(TypeError):
                    env["length"]([x, y])

    def test_ordinary_vector_checks_and_python_subclass(self):
        env, python = self.compile("""
            (define (read v i) (vector-ref v i))
            (define (literal v) (vector-ref v 0))
            (define (write v i x) (vector-set! v i x) v)
            (define (size v) (vector-length v))
        """)
        self.assertIn("v[i]", python)
        self.assertIn("v[i] = x", python)
        self.assertIn("v[0]", python)
        for foreign in ((1, 2), "ab", bytearray([1, 2])):
            with self.assertRaises(TypeError):
                env["literal"](foreign)
            with self.assertRaises(TypeError):
                env["write"](foreign, 0, 3)
        for index in (-1, 2, 2**100, True, 1.0):
            with self.assertRaisesRegex(IndexError, "vector-ref: index out of range"):
                env["read"]([1, 2], index)
            with self.assertRaisesRegex(IndexError, "vector-set!: index out of range"):
                env["write"]([1, 2], index, 9)

        class ForeignList(list):
            def __getitem__(self, index):
                return 42

            def __setitem__(self, index, value):
                super().__setitem__(index, value + 1)

        vec = ForeignList([1, 2])
        self.assertEqual(env["literal"](vec), 42)
        self.assertIs(env["write"](vec, 1, 10), vec)
        self.assertEqual(list(vec), [1, 11])

    def test_numeric_subclass_and_actual_index_validation(self):
        env, _ = self.compile("""
            (import (srfi 160 f64) (srfi 160 f32))
            (define (get v i) (f64vector-ref v i))
            (define (set v i x) (f64vector-set! v i x) v)
        """)
        kind = rt._TYPES["f64"]
        calls = []

        class ForeignVector(rt.NumericVector):
            def __getitem__(self, index):
                calls.append(("read", index))
                return super().__getitem__(index)

            def __setitem__(self, index, value):
                calls.append(("write", index))
                super().__setitem__(index, value)

        v = ForeignVector(kind, array("d", [1.0, 2.0]))
        self.assertEqual(env["get"](v, 1), 2.0)
        self.assertIs(env["set"](v, 0, 3.0), v)
        self.assertEqual(calls, [("read", 1), ("write", 0)])
        wrong = rt.from_elements("f32", [1.0])
        with self.assertRaises(TypeError):
            env["get"](wrong, 0)
        with self.assertRaises(TypeError):
            env["set"](wrong, 0, 2.0)

    def test_rebinding_and_hygienic_macro(self):
        env, python = self.compile("""
            (import (rename (srfi 160 f64) (f64vector-ref read-f64)))
            (define-syntax slot (syntax-rules () ((_ v i) (read-f64 v i))))
            (define (get v i) (let ((read-f64 (lambda (v i) 99))) (slot v i)))
            (define (shadow v i) (let ((read-f64 (lambda (v i) 99))) (read-f64 v i)))
        """)
        self.assertIn("v._data[i]", python)
        v = rt.from_elements("f64", [3.0])
        self.assertEqual(env["get"](v, 0), 3.0)
        self.assertEqual(env["shadow"](v, 0), 99)
        # A new Python value in the global after compilation must not be
        # replaced with an intrinsic. The guard is on the actual procedure.
        env["read__f64"] = lambda v, i: 77
        self.assertEqual(env["get"](v, 0), 77)

    def test_effectful_arguments_and_assigned_locals_remain_calls(self):
        env, python = self.compile("""
            (import (srfi 160 f64))
            (define (effects v note)
              (f64vector-set! (note v) (note 0) (note 9.0))
              (f64vector-ref (note v) (note 0)))
            (define (assigned v i)
              (set! i (+ i 1))
              (f64vector-ref v i))
        """)
        self.assertNotIn("v._data[", python)
        calls = []

        def note(x):
            calls.append(x)
            return x

        v = rt.from_elements("f64", [1.0, 2.0])
        self.assertEqual(env["effects"](v, note), 9.0)
        self.assertEqual(calls, [v, 0, 9.0, v, 0])
        self.assertEqual(env["assigned"](v, 0), 2.0)

    def test_emitted_python_can_execute_again(self):
        _, python = self.compile("""
            (import (srfi 160 f64))
            (define (get v i) (f64vector-ref v i))
            (define (write v i x) (f64vector-set! v i x) v)
        """)
        env = {"__name__": "vector_fast_paths_replayed"}
        exec(python, env)
        v = rt.from_elements("f64", [0.0, 1.0])
        self.assertEqual(env["get"](v, 1), 1.0)
        self.assertEqual(list(env["write"](v, 0, 3.0)), [3.0, 1.0])


if __name__ == "__main__":
    unittest.main()
