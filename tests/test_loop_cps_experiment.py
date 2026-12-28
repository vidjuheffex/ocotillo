import unittest
from pathlib import Path

from experiments.effects import compile_graph
from experiments.persistent_cps import Suspended
from experiments.selective_cps import TaskOutcome, make_mutex, new_compiler
from ocotillo import names


class LoopRegions(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()
        self.env = self.c.env
        self.log = []
        self.env["mark"] = self.log.append

    def pending(self, runtime):
        state = TaskOutcome()
        self.env["job"] = runtime.make_pending(
            False, make_mutex(), True, state.wait, state.callbacks.register
        )
        return state

    def test_foreign_loop_has_one_entry_and_bounded_stack(self):
        self.env["step"] = lambda n: n + 1
        r = compile_graph(self.c, """
          (define (entry)
            (let loop ((i 0) (n 0))
              (if (= i 100000) n (loop (+ i 1) (step n)))))
        """)
        self.assertEqual(self.env["entry"](), 100000)
        self.assertEqual((r.loop_entries, r.loop_exits), (1, 0))
        self.assertLessEqual(r.max_depth, 1)

    def test_mid_loop_rebinding_to_await_never_replays_argument(self):
        def step(i):
            if i == 1:
                self.env["step"] = self.env[names.munge("await")]
            return i

        self.env["step"] = step
        r = compile_graph(self.c, """
          (define (entry)
            (let loop ((i 0) (total 0))
              (if (= i 4) total
                  (loop (+ i 1)
                        (+ total (step (begin (mark i) (if (= i 2) job i))))))))
        """, cooperative_spawn=True)
        state = self.pending(r)
        parked = r.enter(self.env["entry"])
        self.assertIsInstance(parked, Suspended)
        self.assertEqual(self.log, [0, 1, 2])
        self.assertEqual((r.loop_entries, r.loop_exits), (1, 1))
        self.env["step"] = step
        state.publish(lambda: 38)
        self.assertEqual(parked.resume().value, 42)
        self.assertEqual(self.log, [0, 1, 2, 3])
        self.assertEqual(r.loop_entries, 2)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            parked.resume()

    def test_inner_exit_preserves_outer_operands_and_wind(self):
        r = compile_graph(self.c, """
          (define (entry)
            (dynamic-wind
              (lambda () (mark -1))
              (lambda ()
                (let outer ((i 0) (total 0))
                  (if (= i 3) total
                      (outer (+ i 1)
                        (+ total
                           (let inner ((j 0) (part 0))
                             (if (= j 3) part
                                 (begin
                                   (mark (+ (* 10 i) j))
                                   (inner (+ j 1)
                                     (+ part (if (= (+ (* 10 i) j) 11)
                                                 (await job) 1)))))))))))
              (lambda () (mark -2))))
        """, cooperative_spawn=True)
        state = self.pending(r)
        parked = r.enter(self.env["entry"])
        self.assertIsInstance(parked, Suspended)
        self.assertEqual(self.log, [-1, 0, 1, 2, 10, 11])
        self.assertEqual(r.loop_exits, 1)
        state.publish(lambda: 34)
        self.assertEqual(parked.resume().value, 42)
        self.assertEqual(self.log, [-1, 0, 1, 2, 10, 11, 12, 20, 21, 22, -2])

    def test_nested_capture_reusable_from_scheme(self):
        r = compile_graph(self.c, """
          (define saved #f)
          (define (selected x)
            (let outer ((i 0) (sum x))
              (if (= i 2) sum
                  (outer (+ 1 i)
                    (+ sum (let inner ((j 0) (part 0))
                             (if (= j 2) part
                                 (inner (+ j 1)
                                    (+ part (if (= (+ i j) 0)
                                                (call/cc (lambda (k) (set! saved k) 1))
                                                0))))))))))
        """)
        fixture = Path(__file__).parents[1] / "experiments/persistent_cps_checks.scm"
        self.c.run(fixture.read_text(), fixture)
        self.assertEqual(self.env[names.munge("persistent-passes")], 3)
        self.assertEqual(self.env[names.munge("persistent-fails")], 0)
        self.assertEqual(r.loop_exits, 1)

    def test_capture_immutable_iterations_and_live_outer_cell(self):
        self.env["keep"] = self.log.append
        r = compile_graph(self.c, """
          (define (entry x)
            (let loop ((i 0))
              (if (= i 3) (set! x 40)
                  (begin (keep (lambda () (+ x i))) (loop (+ i 1))))))
        """)
        self.env["entry"](0)
        self.assertEqual([fn() for fn in self.log], [40, 41, 42])
        self.assertEqual(r.loop_entries, 0)

    def test_foreign_failure_runs_cleanup_without_replay(self):
        def fail(i):
            self.log.append(i)
            if i == 3:
                raise ValueError("failed")

        self.env["step"] = fail
        r = compile_graph(self.c, """
          (define (entry)
            (dynamic-wind
              (lambda () (mark -1))
              (lambda () (let loop ((i 0)) (step i) (loop (+ 1 i))))
              (lambda () (mark -2))))
        """)
        with self.assertRaisesRegex(ValueError, "failed"):
            self.env["entry"]()
        self.assertEqual(self.log, [-1, 0, 1, 2, 3, -2])
        self.assertEqual((r.loop_entries, r.loop_exits), (1, 0))

    def test_native_closures_retain_distinct_iteration_values(self):
        self.env["keep"] = self.log.append
        r = compile_graph(self.c, """
          (define (entry)
            (let loop ((i 0))
              (if (= i 3) #t
                  (begin (keep (lambda () i)) (loop (+ i 1))))))
        """)
        self.assertTrue(self.env["entry"]())
        self.assertEqual([fn() for fn in self.log], [0, 1, 2])
        self.assertEqual((r.loop_entries, r.loop_exits), (1, 0))

    def test_three_levels_of_partial_sums(self):
        r = compile_graph(self.c, """
          (define (entry)
            (let a ((i 0))
              (if (= i 0) (a 1)
                  (+ 10 (let b ((j 0))
                          (if (= j 0) (b 1)
                              (+ 20 (let c ((k 0))
                                      (if (= k 0) (c 1)
                                          (+ 11 (await job)))))))))))
        """, cooperative_spawn=True)
        state = self.pending(r)
        parked = r.enter(self.env["entry"])
        self.assertIsInstance(parked, Suspended)
        self.assertEqual((r.loop_entries, r.loop_exits), (3, 1))
        state.publish(lambda: 1)
        self.assertEqual(parked.resume().value, 42)
