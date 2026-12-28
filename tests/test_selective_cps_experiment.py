"""Regression checks for the isolated continuation experiment."""

import asyncio
import threading
import unittest
from pathlib import Path

from experiments.selective_cps import (
    Done,
    ForeignBoundaryError,
    Machine,
    Parked,
    compile_selected,
    future_adapters,
    new_compiler,
    run,
)
from ocotillo import names
from ocotillo.runtime import control_runtime as control
from ocotillo.runtime.pairs import scheme_list


class CooperativeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.compiler = new_compiler()
        self.adapters = future_adapters(self.compiler, cooperative_spawn=True)
        self.env = self.compiler.env
        compile_selected(self.compiler, """
          (define (pure x) (+ x 1))
          (define (nested f) (+ 1 (await f)))
          (define (forward f) (+ 1 (nested f)))
          (define (load-data f update)
            (async (update (forward f))))
          (define (get-data f update) (await (load-data f update)))
          (define (map-wait fs) (map nested fs))
          (define (apply-wait f) (apply nested (list f)))
          (define (multi f)
            (call-with-values (lambda () (await f)) list))
          (define (down n f)
            (if (= n 0) (await f) (other (- n 1) f)))
          (define (other n f)
            (if (= n 0) (await f) (down (- n 1) f)))
          (define (foreign fn f) (fn nested f))
          (define (capture f) (lambda () (await f)))
          (define (raise-in-task x) (async (raise x)))
        """)

    def proc(self, name):
        return self.env[names.munge(name)]

    def machine(self, name, *args):
        return Machine(self.proc(name), *args, adapters=self.adapters)

    def gate_future(self, value):
        gate = threading.Event()
        self.addCleanup(gate.set)

        def produce():
            if not gate.wait(5):
                raise TimeoutError("test gate was not released")
            return value

        return gate, self.proc("spawn")(produce)

    async def test_same_thread_async_and_nested_wait(self):
        gate, future = self.gate_future(40)
        seen = []
        owner = threading.get_ident()
        task = asyncio.create_task(run(self.machine(
            "get-data", future, lambda value: seen.append((value, threading.get_ident()))
        )))
        # Both tasks must get a turn while the native producer is pending.
        for _ in range(3):
            await asyncio.sleep(0)
        self.assertFalse(task.done())
        self.assertEqual(seen, [])
        gate.set()
        await asyncio.wait_for(task, 2)
        self.assertEqual(seen, [(42, owner)])

    async def test_one_shot_delimited_resume(self):
        gate, future = self.gate_future(40)
        machine = self.machine("forward", future)
        parked = machine.advance()
        self.assertIsInstance(parked, Parked)
        with self.assertRaisesRegex(RuntimeError, "already started"):
            machine.advance()
        gate.set()
        # Wait for the real producer without blocking the event loop.
        await asyncio.to_thread(self.proc("touch"), future)
        state = parked.resume()
        self.assertIsInstance(state, Done)
        self.assertEqual(state.value, 42)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            parked.resume()

    async def test_map_and_apply_suspend_through_foreign_runtime_adapters(self):
        gate, future = self.gate_future(41)
        tasks = [asyncio.create_task(run(self.machine("map-wait", scheme_list(future, future)))),
                 asyncio.create_task(run(self.machine("apply-wait", future)))]
        await asyncio.sleep(0)
        self.assertTrue(all(not task.done() for task in tasks))
        gate.set()
        mapped, applied = await asyncio.wait_for(asyncio.gather(*tasks), 2)
        self.assertEqual(mapped, scheme_list(42, 42))
        self.assertEqual(applied, 42)

    async def test_tail_calls_preserve_bounded_stack(self):
        future = self.proc("spawn")(lambda: 42)
        machine = self.machine("down", 100_000, future)
        self.assertEqual(await run(machine), 42)
        self.assertLessEqual(machine.max_depth, 3)

    async def test_pure_and_ordinary_python_interop(self):
        self.assertFalse(hasattr(self.proc("pure"), "_experiment_raw"))
        self.assertEqual(self.proc("pure")(41), 42)
        future = self.proc("spawn")(lambda: 40)
        self.assertEqual(self.proc("forward")(future), 42)
        closure = self.proc("capture")(future)
        self.assertEqual(closure(), 40)
        self.assertEqual(await run(Machine(closure, adapters=self.adapters)), 40)

    async def test_cancellation_does_not_cancel_shared_future(self):
        gate, future = self.gate_future(40)
        task = asyncio.create_task(run(self.machine("forward", future)))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(self.proc("future-ready?")(future))
        gate.set()
        self.assertEqual(await run(self.machine("forward", future)), 42)

    async def test_lazy_and_multiple_values(self):
        started = []
        future = self.proc("make-lazy-future")(
            lambda: (started.append(True), self.proc("values")(1, 2))[1]
        )
        self.assertEqual(started, [])
        self.assertEqual(await run(self.machine("multi", future)), scheme_list(1, 2))
        self.assertEqual(started, [True])

    async def test_false_and_failure(self):
        future = self.proc("spawn")(lambda: False)
        closure = self.proc("capture")(future)
        self.assertIs(await run(Machine(closure, adapters=self.adapters)), False)
        future = await run(self.machine("raise-in-task", "broken"))
        with self.assertRaises(Exception) as raised:
            await run(Machine(self.proc("await"), future, adapters=self.adapters))
        self.assertEqual(raised.exception.payload, "broken")

    async def test_unsupported_foreign_boundary_fails_without_blocking(self):
        gate, future = self.gate_future(41)
        with self.assertRaises(ForeignBoundaryError):
            await run(self.machine("foreign", lambda f, value: f(value), future))
        gate.set()

    async def test_task_creation_snapshots_parameter_bindings(self):
        self.compiler.run("(define p (make-parameter 0))")
        compile_selected(self.compiler, "(define (launch) (async (p)))")
        machine = self.machine("launch")
        state = control.run_with_parameter_bindings(machine.advance, [(self.proc("p"), 42)])
        self.assertIsInstance(state, Done)
        self.assertEqual(self.proc("p")(), 0)
        result = await run(Machine(self.proc("await"), state.value, adapters=self.adapters))
        self.assertEqual(result, 42)
        self.assertEqual(self.proc("p")(), 0)

    async def test_srfi64_synchronous_scheme_boundary(self):
        fixture = Path(__file__).resolve().parents[1] / "experiments" / "selective_cps_checks.scm"
        self.compiler.run(fixture.read_text(), fixture)
        self.assertEqual(self.proc("cps-failures"), 0)
        self.assertEqual(self.proc("cps-passes"), 4)

    async def test_regular_compiler_stays_installed(self):
        emitted = self.compiler.run("(define (normal f x) (f x))")
        self.assertNotIn("_Z_experiment_", emitted)
        self.assertEqual(self.proc("normal")(lambda x: x + 1, 41), 42)
