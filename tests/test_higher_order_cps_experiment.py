import unittest
from pathlib import Path

from experiments.effects import Effect, compile_graph, numeric_data
from experiments.persistent_cps import Suspended
from experiments.selective_cps import TaskOutcome, make_mutex, new_compiler
from ocotillo import names
from ocotillo.runtime.pairs import Pair, scheme_list


class HigherOrder(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()
        self.env = self.c.env

    def test_forwarded_slots_and_recursive_fold(self):
        r = compile_graph(self.c, """
          (define (entry xs seed f) (relay seed f xs))
          (define (relay seed f xs) (fold f seed xs))
          (define (fold step sum xs)
            (if (null? xs) sum (fold step (step sum (car xs)) (cdr xs))))
          (define (total) (entry (list 1 2 3) 36 +))
        """)
        self.assertEqual(r.effects["entry"].callbacks, {2})
        self.assertEqual(r.effects["relay"].callbacks, {1})
        self.assertEqual(r.effects["fold"].callbacks, {0})
        self.assertEqual(self.env["total"](), 42)
        self.assertEqual(r.hits, 1)
        self.assertEqual(self.env["entry"](scheme_list(1, 2, 3), 36, lambda a, b: a+b), 42)
        self.assertGreater(r.misses, 0)

    def test_alias_composition_and_mutable_capture(self):
        self.c.run("(define transform map)")
        r = compile_graph(self.c, """
          (define (compose f g) (lambda (x) (f (g x))))
          (define (total)
            (let ((sum 0) (step (compose (lambda (x) (* x 2)) (lambda (x) (+ x 1)))))
              (for-each (lambda (n) (set! sum (+ n sum))) (transform step (list 9 10)))
              sum))
        """)
        self.assertEqual(self.env["total"](), 42)
        self.assertEqual(r.hits, 1)
        self.c.run("(set! transform (lambda (f xs) (list 7)))")
        self.assertEqual(self.env["total"](), 7)
        self.assertGreater(r.misses, 0)

    def test_rebound_dependency_suspends_inside_callback_once(self):
        r = compile_graph(self.c, """
          (define (leaf x) (+ x 1))
          (define (use f) (+ 1 (f 40)))
          (define (entry) (use (lambda (x) (leaf x))))
          (define (waiter x) (await job))
        """, cooperative_spawn=True)
        self.assertEqual(self.env["entry"](), 42)
        self.assertEqual(r.hits, 1)
        state = TaskOutcome()
        self.env["job"] = r.make_pending(False, make_mutex(), True, state.wait,
                                         state.callbacks.register)
        self.c.run("(set! leaf waiter)")
        parked = r.enter(self.env["entry"])
        self.assertIsInstance(parked, Suspended)
        self.assertGreater(r.misses, 0)
        state.publish(lambda: 41)
        self.assertEqual(parked.resume().value, 42)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            parked.resume()

    def test_escaping_callback_keeps_live_globals(self):
        r = compile_graph(self.c, """
          (define (leaf x) (+ x 1))
          (define (factory) (lambda (x) (leaf x)))
          (define (identity x) x)
          (define (mixed f) (f 1) f)
          (define (escape) (identity (factory)))
          (define (both) (mixed (factory)))
        """)
        callbacks = [self.env[name]() for name in ("escape", "both")]
        self.c.run("(set! leaf (lambda (x) (+ x 2)))")
        for f in callbacks:
            self.assertEqual(f(40), 42)
        for name in ("escape", "both"):
            self.assertNotIn(self.env[name], r.fast)

    def test_mutated_list_falls_back_without_probing_foreign_operators(self):
        seen = []

        class Foreign:
            def __add__(self, value):
                seen.append(value)
                return 42

        r = compile_graph(self.c, """
          (define xs (list 41))
          (define (entry) (car (map (lambda (n) (+ n 1)) xs)))
        """)
        self.assertEqual(self.env["entry"](), 42)
        self.env["xs"].car = Foreign()
        self.assertEqual(self.env["entry"](), 42)
        self.assertEqual((r.hits, r.misses, seen), (1, 1, [1]))
        self.assertFalse(numeric_data(Pair(1, 2)))
        cycle = scheme_list(0, 1, 2)
        cycle.cdr.cdr.cdr = cycle.cdr
        self.assertFalse(numeric_data(cycle))

    def test_capture_in_forwarded_lambda_srfi64(self):
        r = compile_graph(self.c, """
          (define saved #f)
          (define (invoke f n) (f n))
          (define (forward n f) (invoke f n))
          (define (selected x)
            (+ x (forward 1 (lambda (v) (call/cc (lambda (k) (set! saved k) v))))))
        """)
        self.assertTrue(r.effects["selected"].effects & Effect.CAPTURE)
        fixture = Path(__file__).parents[1] / "experiments/persistent_cps_checks.scm"
        self.c.run(fixture.read_text(), fixture)
        self.assertEqual(self.env[names.munge("persistent-passes")], 3)
        self.assertEqual(self.env[names.munge("persistent-fails")], 0)

    def test_tail_recursion_modulo_cons_above_python_stack_limit(self):
        r = compile_graph(self.c, """
          (define (build n)
            (if (= n 0) '() (cons n (build (- n 1)))))
          (define (entry n) (length (build n)))
        """)
        self.assertEqual(self.env["entry"](20000), 20000)
        self.assertEqual(r.hits, 1)

    def test_named_callback_and_rebinding_to_capture(self):
        r = compile_graph(self.c, """
          (define saved #f)
          (define (inc n) (+ n 1))
          (define (entry) (+ 1 (car (map inc (list 40)))))
          (define (capture n) (call/cc (lambda (k) (set! saved k) n)))
        """)
        self.assertEqual(self.env["entry"](), 42)
        self.assertEqual(r.hits, 1)
        self.c.run("(set! inc capture)")
        self.assertEqual(self.env["entry"](), 41)
        self.assertEqual(self.env["saved"](98), 99)
        self.assertGreater(r.misses, 0)
