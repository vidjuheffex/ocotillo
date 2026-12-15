"""Regression coverage for proven induction variables and counted vector loops."""

from array import array
import unittest

from ocotillo.lang.module import Session
from ocotillo.runtime import srfi160_runtime as rt


class VectorLoopTests(unittest.TestCase):
    def compile(self, source):
        session = Session({"__name__": "vector_loops"})
        python = session.run("(import (scheme base) (srfi 160 f64) (srfi 160 u32))\n" + source)
        return session.env, python

    def test_named_let_do_and_expression_loop(self):
        env, python = self.compile("""
            (define (named v n)
              (let loop ((i 0) (sum 0.0))
                (if (= i n) (vector i sum)
                    (loop (+ i 1) (+ sum (f64vector-ref v i))))))
            (define (do-sum v n)
              (do ((i 0 (+ i 1)) (sum 0.0 (+ sum (f64vector-ref v i))))
                  ((>= i n) (vector i sum))))
            (define (expression v n)
              (+ 5 (let loop ((i 0) (sum 0.0))
                (if (< i n) (loop (+ i 1) (+ sum (f64vector-ref v i))) sum))))
        """)
        self.assertEqual(python.count("for i in _Z_builtins_range(i, n):"), 3)
        self.assertNotIn("_Z_builtins_type(i)", python)
        self.assertIn("v.kind is _Z_vector_kind_f64", python)
        self.assertIn("is _Z_vector_procedure_f64_ref", python)
        v = rt.from_elements("f64", [1.0, 2.0, 3.0])
        for n in (3, 3.0):
            self.assertEqual(env["named"](v, n), [3, 6.0])
            self.assertEqual(env["do__sum"](v, n), [3, 6.0])
            self.assertEqual(env["expression"](v, n), 11.0)
        self.assertEqual(env["named"](None, 0), [0, 0.0])
        self.assertEqual(env["do__sum"](None, -1), [0, 0.0])
        self.assertEqual(env["expression"](None, -1), 5.0)
        # With the original callable missing, an empty loop never reads it.
        del env["f64vector__ref"]
        self.assertEqual(env["named"](None, 0), [0, 0.0])

    def test_foreign_bound_keeps_original_comparisons(self):
        env, _ = self.compile("""
            (define (read-n v n)
              (let loop ((i 0) (sum 0.0))
                (if (= i n) sum (loop (+ i 1) (+ sum (f64vector-ref v i))))))
        """)
        seen = []

        class Limit(int):
            def __eq__(self, other):
                seen.append(other)
                return super().__eq__(other)

        v = rt.from_elements("f64", [1.0, 2.0, 3.0])
        self.assertEqual(env["read__n"](v, Limit(3)), 6.0)
        self.assertEqual(seen, [0, 1, 2, 3])
        self.assertEqual(env["read__n"](v, True), 1.0)

    def test_bound_order_and_simultaneous_steps(self):
        env, python = self.compile("""
            (define (mixed v n note)
              (let loop ((i 1) (a 10) (b 20))
                (if (>= i n) (vector i a b)
                    (let ((x (f64vector-ref v i)))
                      (loop (+ 1 i) (note (+ b x)) (note a))))))
        """)
        self.assertIn("for i in _Z_builtins_range", python)
        v = rt.from_elements("f64", [0.0, 1.0, 2.0])
        for limit in (3, 3.0):
            seen = []

            def note(x):
                seen.append(x)
                return x

            self.assertEqual(env["mixed"](v, limit, note), [3, 12.0, 21.0])
            self.assertEqual(seen, [21.0, 10, 12.0, 21.0])
        self.assertEqual(env["mixed"](None, 0, None), [1, 10, 20])

    def test_rebound_procedure_and_mutated_storage_seen_each_iteration(self):
        env, python = self.compile("""
            (define (read-n v n callback)
              (let loop ((i 0) (sum 0.0))
                (if (= i n) sum
                    (begin (callback i)
                           (loop (+ i 1) (+ sum (f64vector-ref v i)))))))
        """)
        self.assertIn("for i in _Z_builtins_range", python)
        v = rt.from_elements("f64", [1.0, 2.0, 3.0])
        original = env["f64vector__ref"]

        def replace(i):
            if i == 1:
                env["f64vector__ref"] = lambda v, i: 10.0

        self.assertEqual(env["read__n"](v, 3, replace), 21.0)
        env["f64vector__ref"] = original

        def swap_data(i):
            if i == 1:
                v._data = array("d", [8.0, 8.0, 8.0])

        self.assertEqual(env["read__n"](v, 3, swap_data), 17.0)

        def swap_kind(i):
            if i == 1:
                v.kind = rt._TYPES["f32"]

        with self.assertRaises(TypeError):
            env["read__n"](v, 3, swap_kind)

    def test_upper_bound_checks_and_partial_writes(self):
        env, _ = self.compile("""
            (define (write-n v n)
              (do ((i 0 (+ i 1))) ((= i n) i)
                (u32vector-set! v i 99)))
            (define (ordinary v n)
              (let loop ((i 0))
                (if (= i n) i (begin (vector-set! v i 99) (loop (+ i 1))))))
        """)
        for v, proc in ((rt.from_elements("u32", [1, 2]), env["write__n"]),
                        ([1, 2], env["ordinary"])):
            with self.assertRaises(IndexError):
                proc(v, 3)
            self.assertEqual(list(v), [99, 99])

    def test_nonproofs_keep_checked_indices(self):
        env, python = self.compile("""
            (define (decreasing v)
              (do ((i 0 (- i 1))) ((= i -2) 0) (f64vector-ref v i)))
            (define (unknown v start)
              (let loop ((i start))
                (if (= i 2) 0 (begin (f64vector-ref v i) (loop (+ i 1))))))
            (define (branching v)
              (let loop ((i 0))
                (if (= i -2) 0
                    (begin (f64vector-ref v i)
                           (if (= i 0) (loop (- i 1)) (loop (+ i 1)))))))
            (define (assigned v)
              (let loop ((i 0))
                (set! i -1)
                (if (= i 2) 0 (begin (f64vector-ref v i) (loop (+ i 1))))))
        """)
        self.assertNotIn("_Z_builtins_range", python)
        v = rt.from_elements("f64", [1.0, 2.0])
        for proc, args in ((env["decreasing"], (v,)), (env["unknown"], (v, -1)),
                           (env["unknown"], (v, 0.0)), (env["branching"], (v,)),
                           (env["assigned"], (v,))):
            with self.subTest(proc=proc.__name__, args=args):
                with self.assertRaises(ValueError):
                    proc(*args)

    def test_shadowed_increment_is_not_an_induction_proof(self):
        env, python = self.compile("""
            (define (shadowed v)
              (let ((+ (lambda (a b) (- a b))))
                (let loop ((i 0))
                  (if (= i -2) 0
                      (begin (f64vector-ref v i) (loop (+ i 1)))))))
        """)
        self.assertNotIn("_Z_builtins_range", python)
        self.assertIn("_Z_builtins_type(i)", python)
        with self.assertRaises(ValueError):
            env["shadowed"](rt.from_elements("f64", [1.0, 2.0]))

    def test_source_debugging_keeps_dynamic_index_checks(self):
        session = Session({"__name__": "vector_loops_debug"},
                          filename="debug_loops.scm", source_locations=True)
        python = session.run("""
            (import (scheme base) (srfi 160 f64))
            (define (read-n v n)
              (let loop ((i 0) (sum 0.0))
                (if (= i n) sum (loop (+ i 1) (+ sum (f64vector-ref v i))))))
        """)
        self.assertNotIn("_Z_builtins_range", python)
        self.assertIn("_Z_builtins_type(i)", python)
        self.assertEqual(session.env["read__n"](rt.from_elements("f64", [1.0, 2.0]), 2), 3.0)

    def test_nonunit_positive_steps_and_mutable_bounds(self):
        env, python = self.compile("""
            (define (stride v n)
              (let loop ((i 0) (sum 0.0))
                (if (>= i n) sum (loop (+ i 2) (+ sum (f64vector-ref v i))))))
            (define (mutable v n)
              (let loop ((i 0) (sum 0.0))
                (if (>= i n) sum
                    (begin (set! n (- n 1))
                           (loop (+ i 1) (+ sum (f64vector-ref v i)))))))
        """)
        self.assertNotIn("_Z_builtins_range", python)
        self.assertNotIn("_Z_builtins_type(i)", python)
        v = rt.from_elements("f64", [1.0, 2.0, 3.0, 4.0])
        self.assertEqual(env["stride"](v, 4), 4.0)
        self.assertEqual(env["mutable"](v, 4), 3.0)

    def test_captured_counter_uses_steps(self):
        env, python = self.compile("""
            (define (thunks v n)
              (let loop ((i 0) (out '()))
                (if (= i n) out
                    (loop (+ i 1) (cons (lambda () (f64vector-ref v i)) out)))))
        """)
        self.assertIn("run_do", python)
        self.assertNotIn("_Z_builtins_range", python)
        v = rt.from_elements("f64", [1.0, 2.0, 3.0])
        from ocotillo.runtime.pairs import list_to_py
        self.assertEqual([thunk() for thunk in list_to_py(env["thunks"](v, 3))[0]],
                         [3.0, 2.0, 1.0])

    def test_nested_counted_loop_not_versioned_twice(self):
        env, python = self.compile("""
            (define (nested v n)
              (let outer ((i 0) (sum 0.0))
                (if (= i n) sum
                    (outer (+ i 1)
                      (+ sum (f64vector-ref v i)
                        (let inner ((j 0) (s 0.0))
                          (if (= j n) s (inner (+ j 1) (+ s (f64vector-ref v j))))))))))
        """)
        self.assertEqual(python.count("for i in _Z_builtins_range"), 1)
        self.assertNotIn("for j in _Z_builtins_range", python)
        v = rt.from_elements("f64", [1.0, 2.0, 3.0])
        self.assertEqual(env["nested"](v, 3), 24.0)
        self.assertEqual(env["nested"](v, 3.0), 24.0)
        # Generated Python must also work outside the live compiler session.
        replayed = {"__name__": "replay_vector_loops"}
        exec(python, replayed)
        self.assertEqual(replayed["nested"](v, 3), 24.0)


if __name__ == "__main__":
    unittest.main()
