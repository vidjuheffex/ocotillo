"""Compiler regressions for guarded vector accesses and checked fallbacks."""

from array import array
import unittest

from ocotillo import libraries
from ocotillo.lang.module import Compiler
from ocotillo.runtime import srfi160_runtime as rt


class VectorFastPathTests(unittest.TestCase):
    def compile(self, source):
        compiler = Compiler({"__name__": "vector_fast_paths"})
        python = compiler.run("(import (scheme base))\n" + source)
        return compiler.env, python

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

    def test_effectful_arguments_and_assigned_locals_are_captured(self):
        env, python = self.compile("""
            (import (srfi 160 f64))
            (define (effects v note)
              (f64vector-set! (note v) (note 0) (note 9.0))
              (f64vector-ref (note v) (note 0)))
            (define (assigned v i)
              (set! i (+ i 1))
              (f64vector-ref v i))
        """)
        self.assertIn("vector_receiver._data[vector_index] = vector_value", python)
        self.assertIn("vector_receiver._data[vector_index]", python)
        calls = []

        def note(x):
            calls.append(x)
            return x

        v = rt.from_elements("f64", [1.0, 2.0])
        self.assertEqual(env["effects"](v, note), 9.0)
        self.assertEqual(calls, [v, 0, 9.0, v, 0])
        self.assertEqual(env["assigned"](v, 0), 2.0)

    def test_computed_indices_and_values_lower_for_each_scalar_kind(self):
        for tag in ("vector", *rt._TYPES):
            with self.subTest(tag=tag):
                prefix = "vector" if tag == "vector" else f"{tag}vector"
                imports = "" if tag == "vector" else f"(import (srfi 160 {tag}))"
                env, python = self.compile(f"""
                    {imports}
                    (define (read v i) ({prefix}-ref v (+ i 1)))
                    (define (write v i x) ({prefix}-set! v (+ i 1) (+ x x)) v)
                    (define (size v get) ({prefix}-length (get v)))
                """)
                storage = "vector_receiver" if tag in ("vector", "u8") else "vector_receiver._data"
                if not tag.startswith("c"):
                    self.assertIn(f"{storage}[vector_index]", python)
                    self.assertIn(f"{storage}[vector_index] = vector_value", python)
                else:
                    self.assertNotIn(f"{storage}[vector_index]", python)
                self.assertIn("vector_receiver", python)
                value = 1.5 if tag.startswith(("f", "c")) else 1
                v = [value, value] if tag == "vector" else rt.from_elements(tag, [value, value])
                self.assertEqual(env["read"](v, 0), value)
                self.assertIs(env["write"](v, 0, value), v)
                self.assertEqual(list(v), [value, value + value])
                self.assertEqual(env["size"](v, lambda x: x), 2)

    def test_rebound_procedure_and_operand_order(self):
        env, python = self.compile("""
            (define (read receiver index)
              (vector-ref (receiver) (index)))
            (define (write receiver index value)
              (vector-set! (receiver) (index) (value)) 'done)
        """)
        self.assertIn("vector_receiver[vector_index] = vector_value", python)
        events = []
        v = [1, 2]
        original_read, original_write = env["vector__ref"], env["vector__set_Zbang_"]

        def receiver():
            events.append("receiver")
            # The function for this call was fetched before the arguments.
            env["vector__ref"] = lambda v, i: 99
            env["vector__set_Zbang_"] = lambda v, i, x: events.append(("new", v, i, x))
            return v

        def index():
            events.append("index")
            return 1

        def value():
            events.append("value")
            return 7

        self.assertEqual(env["read"](receiver, index), 2)
        self.assertEqual(events, ["receiver", "index"])
        self.assertEqual(env["read"](receiver, index), 99)
        self.assertEqual(events, ["receiver", "index"] * 2)
        events.clear()
        env["vector__ref"], env["vector__set_Zbang_"] = original_read, original_write
        env["write"](receiver, index, value)
        self.assertEqual(events, ["receiver", "index", "value"])
        self.assertEqual(v, [1, 7])
        events.clear()
        env["write"](receiver, index, value)
        self.assertEqual(events, ["receiver", "index", "value", ("new", v, 1, 7)])

    def test_checks_follow_operand_evaluation(self):
        env, _ = self.compile("""
            (import (srfi 160 f64))
            (define (write v index value)
              (vector-set! v (index) (value)) v)
            (define (packed v index value)
              (f64vector-set! v (index) (value)) v)
            (define (read v index) (vector-ref v (index)))
            (define (capture v i)
              (vector-ref v (begin (set! v (vector 99)) i)))
            (define (capture-index v i)
              (vector-set! v i (begin (set! i 1) 9)) v)
        """)
        events = []
        def note(name, result):
            def call():
                events.append(name)
                return result
            return call
        # A receiver/type error must not suppress the remaining operands.
        with self.assertRaises(TypeError):
            env["write"]("not a vector", note("index", 0), note("value", 7))
        self.assertEqual(events, ["index", "value"])
        # Check the actual shape after evaluation (including host callbacks).
        v = [3, 4]
        def empty():
            v.clear()
            return 0
        with self.assertRaisesRegex(IndexError, "vector-ref: index out of range"):
            env["read"](v, empty)
        p = rt.from_elements("f64", [1.0])
        def change_kind():
            p.kind = rt._TYPES["f32"]
            return 2.0
        with self.assertRaises(TypeError):
            env["packed"](p, lambda: 0, change_kind)
        self.assertEqual(env["capture"]([1], 0), 1)
        self.assertEqual(env["capture__index"]([1, 2], 0), [9, 2])
        # If the procedure lookup itself fails, arguments have not run.
        del env["vector__ref"]
        events.clear()
        with self.assertRaises(NameError):
            env["read"]([], note("index", 0))
        self.assertEqual(events, [])

    def test_computed_fallbacks_and_nested_expression_contexts(self):
        env, python = self.compile("""
            (import (srfi 160 u32))
            (define (read v index) (vector-ref v (index)))
            (define (write v index x) (u32vector-set! v (index) (x)) v)
            (define (nested v a b)
              (if a (vector-ref v (+ (vector-ref v (b)) 1)) 17))
            (define (set-return v i)
              (u32vector-set! v (+ i 1) (+ i 2)))
        """)
        for index in (-1, True, 0.5, 2, 2**100):
            with self.assertRaisesRegex(IndexError, "vector-ref: index out of range"):
                env["read"]([0, 1], lambda: index)
        v = rt.from_elements("u32", [0, 1])
        for value in (-1, 2**32, True, 1.0):
            with self.assertRaises(TypeError):
                env["write"](v, lambda: 0, lambda: value)
            self.assertEqual(list(v), [0, 1])
        self.assertIsNone(env["set__return"](v, 0))
        def forbidden():
            raise AssertionError("untaken expression evaluated")
        self.assertEqual(env["nested"]([0, 1], False, forbidden), 17)
        self.assertEqual(env["nested"]([0, 1], True, lambda: 0), 1)
        # Cached Python should be independently executable.
        replay = {"__name__": "replay_computed_vectors"}
        exec(python, replay)
        self.assertEqual(replay["nested"]([0, 1], True, lambda: 0), 1)

    def test_computed_accesses_with_global_and_reentrant_operands(self):
        env, _ = self.compile("""
            (define current (vector 1 2))
            (define (read index) (vector-ref current (index)))
            (define (again v callback) (vector-ref v (callback)))
        """)
        def replace():
            env["current"] = [99]
            return 1
        self.assertEqual(env["read"](replace), 2)
        self.assertEqual(env["read"](lambda: 0), 99)

        def recurse():
            self.assertEqual(env["again"]([100, 200], lambda: 1), 200)
            return 0
        self.assertEqual(env["again"]([3, 4], recurse), 3)

    def test_debug_computed_operands_keep_ordinary_calls(self):
        compiler = Compiler({"__name__": "computed_vector_debug"},
                          filename="computed_vectors.scm", source_locations=True)
        python = compiler.run("""
            (import (scheme base))
            (define (read v i) (vector-ref v (+ i 1)))
        """)
        self.assertNotIn("vector_receiver", python)
        self.assertEqual(compiler.env["read"]([3, 4], 0), 4)

    def test_runtime_built_literal_index_is_checked(self):
        env, python = self.compile("""
            (import (rename (only (srfi 101) quote) (quote rquote)))
            (define (read v) (vector-ref v (rquote 1)))
        """)
        self.assertIn("_Z_builtins_type(vector_index)", python)
        self.assertEqual(env["read"]([3, 4]), 4)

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
