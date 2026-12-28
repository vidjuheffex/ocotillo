import asyncio
import unittest
from pathlib import Path

from experiments.compiled_cps import run_task
from experiments.context_parameters import ContextParameter, with_bindings
from experiments.effects import Effect, compile_graph
from experiments.persistent_cps import Suspended, run
from experiments.selective_cps import TaskOutcome, make_mutex, new_compiler
from ocotillo import names
from ocotillo.runtime import control_runtime as control


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()
        self.env = self.c.env

    def test_transitive_guard_falls_back_then_recovers(self):
        r = compile_graph(self.c, """
          (define saved #f)
          (define (leaf x) (+ x 1))
          (define (mid x) (+ 1 (leaf x)))
          (define (entry x) (+ 1 (mid x)))
          (define (capture x) (call/cc (lambda (k) (set! saved k) x)))
        """)
        self.assertEqual(self.env["entry"](39), 42)
        self.assertEqual(r.hits, 1)
        self.c.run("(define old leaf) (set! leaf capture)")
        self.assertEqual(self.env["entry"](10), 12)
        self.assertEqual(self.env["saved"](40), 42)
        self.assertEqual(self.env["saved"](50), 52)
        self.assertGreater(r.misses, 0)
        self.c.run("(set! leaf old)")
        self.assertEqual(self.env["entry"](39), 42)
        self.assertEqual(r.hits, 2)

    def test_recursive_group_and_rebound_peer(self):
        r = compile_graph(self.c, """
          (define (even n) (if (= n 0) #t (odd (- n 1))))
          (define (odd n) (if (= n 0) #f (even (- n 1))))
        """)
        self.assertTrue(self.env["even"](100000))
        self.assertEqual(r.hits, 1)
        self.c.run("(set! odd (lambda (x) 42))")
        self.assertEqual(self.env["even"](9), 42)
        self.assertGreater(r.misses, 0)

    def test_effects_propagate_across_mutual_recursion(self):
        r = compile_graph(self.c, """
          (define (a n f) (if (= n 0) (await f) (b (- n 1) f)))
          (define (b n f) (a n f))
          (define (outer n f) (+ 1 (b n f)))
          (define (capture f) (call/cc f))
          (define (forward f) (capture f))
        """)
        self.assertEqual(r.effects["outer"].effects, Effect.WAIT)
        self.assertEqual(r.effects["forward"].effects, Effect.CAPTURE)
        self.assertFalse(r.fast)
        self.assertEqual(self.env["outer"](10000, self.env["spawn"](lambda: 41)), 42)
        self.assertLessEqual(r.max_depth, 2)

    def test_conditional_callback_and_opaque_fallback(self):
        r = compile_graph(self.c, """
          (define saved #f)
          (define (inc x) (+ 1 x))
          (define (twice f x) (f (f x)))
          (define (capture x) (call/cc (lambda (k) (set! saved k) x)))
        """)
        self.assertEqual(self.env["twice"](self.env["inc"], 40), 42)
        self.assertEqual(r.hits, 1)
        self.assertEqual(self.env["twice"](self.env["capture"], 9), 9)
        self.assertEqual(self.env["saved"](42), 42)
        self.assertEqual(self.env["twice"](lambda x: x * 2, 2), 8)
        self.assertGreater(r.misses, 0)

    def test_exception_unwind_order_and_after_failure(self):
        compile_graph(self.c, """
          (define (entry mark fail after)
            (dynamic-wind (lambda () (mark 1))
              (lambda () (dynamic-wind (lambda () (mark 2)) fail after))
              (lambda () (mark 4))))
        """)
        log = []

        def fail():
            raise ValueError("body")

        def after():
            log.append(3)
            raise RuntimeError("after")

        with self.assertRaisesRegex(RuntimeError, "after"):
            self.env["entry"](log.append, fail, after)
        self.assertEqual(log, [1, 2, 3, 4])

    def test_srfi64(self):
        compile_graph(self.c, """
          (define saved #f)
          (define (selected x) (+ x (call/cc (lambda (k) (set! saved k) 1))))
        """)
        fixture = Path(__file__).parents[1] / "experiments/persistent_cps_checks.scm"
        self.c.run(fixture.read_text(), fixture)
        self.assertEqual(self.env[names.munge("persistent-passes")], 3)
        self.assertEqual(self.env[names.munge("persistent-fails")], 0)


class AsyncGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_pending_exception_and_cancel_unwind(self):
        c = new_compiler()
        r = compile_graph(c, """
          (define (entry mark f)
            (dynamic-wind (lambda () (mark 1))
              (lambda () (await f)) (lambda () (mark 2))))
        """, cooperative_spawn=True)
        for cancel in (True, False):
            log = []
            state = TaskOutcome()
            future = r.make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)
            task = asyncio.create_task(run_task(r, c.env["entry"], log.append, future))
            await asyncio.sleep(0)
            self.assertEqual(log, [1])
            if cancel:
                task.cancel()
            else:
                state.publish(lambda: control.raise_(ValueError("failed")))
            with self.assertRaises(asyncio.CancelledError if cancel else ValueError):
                await task
            self.assertEqual(log, [1, 2])

    async def test_contexts_and_cooperative_spawn(self):
        c = new_compiler()
        p = c.env["p"] = ContextParameter(0)
        r = compile_graph(c, """
          (define (entry)
            (let ((child (async (p))))
              (p 9)
              (await child)))
        """, cooperative_spawn=True)
        task = with_bindings(lambda: asyncio.create_task(run(r, c.env["entry"])), [(p, 42)])
        self.assertEqual(await task, 42)
        self.assertEqual(p(), 0)

    async def test_rebinding_to_pending_wait(self):
        c = new_compiler()
        r = compile_graph(c, """
          (define (leaf x) (+ 1 x))
          (define (outer x) (+ 1 (leaf x)))
        """, cooperative_spawn=True)
        c.run("(set! leaf await)")
        state = TaskOutcome()
        f = r.make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)
        parked = r.enter(c.env["outer"], f)
        self.assertIsInstance(parked, Suspended)
        state.publish(lambda: 41)
        self.assertEqual(parked.resume().value, 42)

    async def test_scheme_parameterize_reentry_and_child_snapshot(self):
        c = new_compiler()
        p = c.env["p"] = ContextParameter(0)
        r = compile_graph(c, """
          (define saved #f)
          (define (entry)
            (parameterize ((p 41))
              (let ((child (async (p))))
                (p 12)
                (+ (await child)
                   (call/cc (lambda (k) (set! saved k) 1))
                   (p)))))
        """, cooperative_spawn=True)
        self.assertEqual(await run(r, c.env["entry"]), 54)
        self.assertEqual(p(), 0)
        self.assertEqual(c.env["saved"](2), 55)
        self.assertEqual(c.env["saved"](3), 56)
        self.assertEqual(p(), 0)

    async def test_context_parameter_cleanup_on_cancellation(self):
        c = new_compiler()
        p = c.env["p"] = ContextParameter(1)
        r = compile_graph(c, """
          (define (entry f mark)
            (parameterize ((p 42))
              (dynamic-wind (lambda () #f) (lambda () (await f))
                            (lambda () (mark (p))))))
        """, cooperative_spawn=True)
        state = TaskOutcome()
        f = r.make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)
        log = []
        task = asyncio.create_task(run(r, c.env["entry"], f, log.append))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(log, [42])
        self.assertEqual(p(), 1)

    async def test_guard_pending_error_unwinds_before_handler_then_returns(self):
        c = new_compiler()
        r = compile_graph(c, """
          (define (entry f mark)
            (+ 1
              (guard (reason (else (mark reason) 41))
                (dynamic-wind (lambda () (mark 1))
                              (lambda () (await f))
                              (lambda () (mark 2))))))
        """, cooperative_spawn=True)
        state = TaskOutcome()
        future = r.make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)
        log = []
        task = asyncio.create_task(run(r, c.env["entry"], future, log.append))
        await asyncio.sleep(0)
        self.assertEqual(log, [1])
        state.publish(lambda: control.raise_(73))
        self.assertEqual(await task, 42)
        self.assertEqual(log, [1, 2, 73])

    async def test_saved_continuation_reinstates_guard_and_unmatched_outer(self):
        c = new_compiler()
        compile_graph(c, """
          (define saved #f)
          (define (entry)
            (guard (outer (else (+ 1 outer)))
              (guard (inner ((= inner 1) 0))
                (raise (call/cc (lambda (k) (set! saved k) 1))))))
        """)
        self.assertEqual(c.env["entry"](), 0)
        self.assertEqual(c.env["saved"](41), 42)
        self.assertEqual(c.env["saved"](1), 0)
