import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import persistent_cps as vm
from experiments.effects import compile_graph
from experiments.selective_cps import TaskOutcome, make_mutex, new_compiler
from ocotillo import names


class LazyReturns(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()
        self.env = self.c.env

    def future(self, r):
        state = TaskOutcome()
        job = r.make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)
        return state, job

    def test_deep_ordinary_returns_do_not_construct_persistent_frames(self):
        r = compile_graph(self.c, """
          (define (descend n)
            (if (< n 0) (await job) (if (= n 0) 1 (+ n (descend (- n 1))))))
          (define (entry n) (+ 2 (descend n)))
        """)
        with patch.object(vm, "Frame", side_effect=AssertionError("unnecessary frame")):
            self.assertEqual(self.env["entry"](2000), 2001003)
        self.assertGreaterEqual(r.max_depth, 2000)

    def test_ready_wait_skips_promotion_pending_wait_freezes_only_live_callers(self):
        r = compile_graph(self.c, """
          (define (inc x) (+ x 1))
          (define (readjob job) (+ 1 (await job)))
          (define (mid job) (+ (inc 9) (readjob job)))
          (define (entry job) (+ 20 (mid job)))
        """, cooperative_spawn=True)
        ready, first = self.future(r)
        ready.publish(lambda: 11)
        waiting, second = self.future(r)
        with patch.object(vm, "Frame", wraps=vm.Frame) as frames:
            self.assertEqual(r.enter(self.env["entry"], first).value, 42)
            self.assertEqual(frames.call_count, 0)
            parked = r.enter(self.env["entry"], second)
            self.assertIsInstance(parked, vm.Suspended)
            self.assertEqual(frames.call_count, 3)
            self.assertEqual(parked.frame.depth, 3)
            self.assertEqual(parked.frame.parent.operands, (10,))
            waiting.publish(lambda: 11)
            self.assertEqual(parked.resume().value, 42)
            self.assertEqual(frames.call_count, 3)
            with self.assertRaisesRegex(RuntimeError, "already resumed"):
                parked.resume()

    def test_second_capture_shares_first_prefix_and_jump_discards_new_callers(self):
        compile_graph(self.c, """
          (define first #f)
          (define second #f)
          (define (capture)
            (+ 10 (call/cc
                    (lambda (k)
                      (set! first k)
                      (+ 5 (call/cc (lambda (j) (set! second j) 1)))))))
          (define (entry) (+ 100 (capture)))
          (define (invoke k n) (+ 2000 (k n)))
          (define (jump k n) (+ 1000 (invoke k n)))
        """)
        with patch.object(vm, "Frame", wraps=vm.Frame) as frames:
            self.assertEqual(self.env["entry"](), 116)
            self.assertEqual(frames.call_count, 3)
        first, second = self.env["first"], self.env["second"]
        self.assertIs(second.frame.parent, first.frame)
        self.assertEqual(self.env["jump"](second, 2), 117)
        self.assertEqual(first(20), 130)
        self.assertEqual(second(3), 118)

    def test_two_parked_calls_share_no_return_stack(self):
        r = compile_graph(self.c, """
          (define (waiter job) (+ 1 (await job)))
          (define (entry n job) (+ n (waiter job)))
        """, cooperative_spawn=True)
        a, job_a = self.future(r)
        b, job_b = self.future(r)
        x = r.enter(self.env["entry"], 10, job_a)
        y = r.enter(self.env["entry"], 20, job_b)
        b.publish(lambda: 2)
        self.assertEqual(y.resume().value, 23)
        a.publish(lambda: 1)
        self.assertEqual(x.resume().value, 12)

    def test_srfi64_capture_after_returning_from_resumable_sibling(self):
        compile_graph(self.c, """
          (define saved #f)
          (define (maybe x) (if (< x 0) (await job) x))
          (define (save) (call/cc (lambda (k) (set! saved k) 1)))
          (define (selected x) (+ (maybe x) (save)))
        """)
        fixture = Path(__file__).parents[1] / "experiments/persistent_cps_checks.scm"
        self.c.run(fixture.read_text(), fixture)
        self.assertEqual(self.env[names.munge("persistent-passes")], 3)
        self.assertEqual(self.env[names.munge("persistent-fails")], 0)

    def test_loop_to_helpers_promotes_only_at_actual_suspension(self):
        events = []
        self.env["mark"] = events.append
        r = compile_graph(self.c, """
          (define (step i job)
            (mark i)
            (if (= i 2) (+ 5 (await job)) i))
          (define (next i job) (+ 1 (step i job)))
          (define (entry job)
            (let loop ((i 0) (total 0))
              (if (= i 5) total (loop (+ i 1) (+ total (next i job))))))
        """, cooperative_spawn=True)
        waiting, job = self.future(r)
        with patch.object(vm, "Frame", wraps=vm.Frame) as frames:
            parked = r.enter(self.env["entry"], job)
            self.assertEqual((r.loop_entries, r.loop_exits), (1, 1))
            self.assertEqual(events, [0, 1, 2])
            self.assertEqual(frames.call_count, 3)
            self.assertEqual(parked.frame.operands, (5,))
            self.assertEqual(parked.frame.parent.operands, (1,))
            waiting.publish(lambda: 24)
            self.assertEqual(parked.resume().value, 42)
            self.assertEqual(events, list(range(5)))
            self.assertEqual((r.loop_entries, r.loop_exits), (2, 1))
            self.assertEqual(frames.call_count, 3)

    def test_helper_capture_reuses_partial_sums_after_loop_returns(self):
        r = compile_graph(self.c, """
          (define saved #f)
          (define (step i)
            (if (= i 1) (call/cc (lambda (k) (set! saved k) i)) i))
          (define (next i) (+ 10 (step i)))
          (define (entry)
            (let loop ((i 0) (sum 0))
              (if (= i 3) sum (loop (+ i 1) (+ sum (next i))))))
        """)
        self.assertEqual(self.env["entry"](), 33)
        self.assertEqual(r.loop_exits, 1)
        self.assertEqual(self.env["saved"](10), 42)
        self.assertEqual(self.env["saved"](20), 52)

    def test_deep_helper_calls_return_to_iterative_dispatch(self):
        r = compile_graph(self.c, """
          (define (descend n)
            (if (< n 0) (await job)
                (if (= n 0) 0 (+ 1 (descend (- n 1))))))
          (define (entry n)
            (let loop ((i 0) (sum 0))
              (if (= i 2) sum (loop (+ i 1) (+ sum (descend n))))))
        """)
        with patch.object(vm, "Frame", side_effect=AssertionError("unexpected capture")):
            self.assertEqual(self.env["entry"](3000), 6000)
        self.assertEqual(r.loop_exits, 2)
        self.assertGreaterEqual(r.max_depth, 3000)

    def test_conditional_wait_probe_never_leaves_native_loop(self):
        source = Path(__file__).parents[1] / "experiments/lazy-calls.scm"
        r = compile_graph(self.c, source.read_text())
        with patch.object(vm, "Frame", side_effect=AssertionError("unexpected capture")):
            self.assertEqual(self.env["run"](), 200010000)
        self.assertEqual((r.loop_entries, r.loop_exits), (1, 0))
