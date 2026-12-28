import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import persistent_cps as vm
from experiments.effects import compile_graph, plain_data
from experiments.selective_cps import TaskOutcome, make_mutex, new_compiler
from ocotillo import names
from ocotillo.runtime.pairs import Pair, scheme_list
from ocotillo.runtime.symbols import intern

ROOT = Path(__file__).parents[1]


class DirectCalls(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()
        self.env = self.c.env

    def pending(self, r):
        state = TaskOutcome()
        job = r.make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)
        return state, job

    def test_mutual_peer_links_skip_binding_and_classification(self):
        r = compile_graph(self.c, (ROOT / "experiments/recursive-calls.scm").read_text(),
                          cooperative_spawn=True)
        with (patch.object(vm.Closure, "bind", side_effect=AssertionError("bound cells")),
              patch.object(r, "direct_callable", side_effect=AssertionError("classified")),
              patch.object(r, "specialize", wraps=r.specialize) as specialize):
            self.assertEqual(self.env["left"](12, False), 78)
            self.assertEqual(specialize.call_count, 1)
        state, job = self.pending(r)
        parked = r.enter(self.env["right"], -1, job)
        self.assertIsInstance(parked, vm.Suspended)
        state.publish(lambda: 42)
        self.assertEqual(parked.resume().value, 42)

    def test_mutual_recursion_parks_across_multiple_depth_limits(self):
        r = compile_graph(self.c, """
          (define (left n job)
            (if (= 0 n) (await job) (+ 1 (right (- n 1) job))))
          (define (right n job)
            (if (= 0 n) (await job) (+ 1 (left (- n 1) job))))
        """, cooperative_spawn=True)
        state, job = self.pending(r)
        parked = r.enter(self.env["left"], 2000, job)
        self.assertIsInstance(parked, vm.Suspended)
        self.assertEqual(parked.frame.depth, 2000)
        state.publish(lambda: 42)
        self.assertEqual(parked.resume().value, 2042)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            parked.resume()

    def test_rebinding_during_argument_evaluation_respects_loaded_operator(self):
        calls = []

        def change(value):
            calls.append(value)
            self.env["peer"] = self.env[names.munge("await")]
            return value

        self.env["change"] = change
        r = compile_graph(self.c, """
          (define (peer x) (if (< x 0) (await job) (+ x 1)))
          (define (entry x) (+ 1 (peer (change x))))
        """, cooperative_spawn=True)
        old = self.env["peer"]
        self.assertEqual(self.env["entry"](40), 42)
        state, job = self.pending(r)
        parked = r.enter(self.env["entry"], job)
        self.assertIsInstance(parked, vm.Suspended)
        state.publish(lambda: 41)
        self.assertEqual(parked.resume().value, 42)
        self.assertEqual(calls, [40, job])
        self.env["peer"] = old
        self.assertEqual(self.env["entry"](8), 10)

    def test_rebound_recursive_peer_captures_srfi64(self):
        compile_graph(self.c, """
          (define saved #f)
          (define (left n) (if (= n 0) (await job) (+ 0 (right (- n 1)))))
          (define (right n) (if (= n 0) 1 (+ 0 (left (- n 1)))))
          (define (capture n) (call/cc (lambda (k) (set! saved k) 1)))
          (define (selected x) (+ x (left 3)))
        """)
        self.assertEqual(self.env["selected"](41), 42)
        self.c.run("(set! right capture)")
        fixture = ROOT / "experiments/persistent_cps_checks.scm"
        self.c.run(fixture.read_text(), fixture)
        self.assertEqual(self.env[names.munge("persistent-passes")], 3)
        self.assertEqual(self.env[names.munge("persistent-fails")], 0)

    def test_symbolic_recursion_checks_bindings_at_entry(self):
        r = compile_graph(self.c, (ROOT / "benchmarks/workloads/deriv.scm").read_text())
        self.assertEqual(r.routes["run"], "guarded")
        with patch.object(vm.Closure, "bind", side_effect=AssertionError("recursive binding")):
            result = self.env["run"]()
        self.assertGreater(result, 0)
        self.assertEqual(r.hits, 1)
        eq = names.munge("eq?")
        original = self.env[eq]
        self.env[eq] = lambda a, b: False
        self.assertEqual(self.env["deriv"](intern("x")), 0)
        self.assertGreater(r.misses, 0)
        self.env[eq] = original
        self.assertEqual(self.env["deriv"](intern("x")), 1)

    def test_symbolic_guard_rechecks_mutation_without_user_hooks(self):
        class Foreign:
            def __eq__(self, other):
                raise AssertionError("foreign equality")

            def __iter__(self):
                raise AssertionError("foreign iteration")

        inner = scheme_list(intern("x"))
        tree = scheme_list(inner, 2)
        self.assertTrue(plain_data(tree))
        self.assertFalse(plain_data(scheme_list(inner, inner)))
        self.assertFalse(plain_data(Pair(intern("x"), 2)))
        inner.car = tree
        self.assertFalse(plain_data(tree))
        inner.car = Foreign()
        self.assertFalse(plain_data(tree))

    def test_nonrecursive_named_let_can_still_run_as_leaf(self):
        compile_graph(self.c, "(define (entry mark) (mark (let once ((n 41)) (+ 1 n))))")
        self.assertEqual(self.env["entry"](lambda x: x), 42)
