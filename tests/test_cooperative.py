"""Exercise the normal Scheme compiler, real SRFI records and an asyncio host."""

import ast
import asyncio
import threading
import unittest
from unittest.mock import patch

from ocotillo import names
from ocotillo.lang.module import Compiler
from ocotillo.runtime import control_runtime as control
from ocotillo.runtime import cooperative as host
from ocotillo.runtime.pairs import list_to_py
from ocotillo.runtime.srfi18_runtime import make_mutex


class Cooperative(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.compiler = Compiler()
        self.compiler.run("""
          (import (scheme base) (srfi 290)
                  (only (ocotillo future core) make-pending-future))
          (define p (make-parameter 0))
        """)
        self.env = self.compiler.env
        self.seen = []
        self.env["record"] = self.seen.append
        self.state = host._Outcome()
        self.env["job"] = self.proc("make-pending-future")(
            False, make_mutex(), True, self.state.wait, self.state.callbacks.register
        )

    def proc(self, name):
        return self.env[names.munge(name)]

    def launch(self, body):
        self.compiler.run(f"(define (launch) (async {body}))")
        return self.env["launch"]()

    async def result(self, future):
        loop = asyncio.get_running_loop()
        done = asyncio.Event()
        withdraw = self.proc("future-on-ready!")(
            future, lambda _: loop.call_soon_threadsafe(done.set)
        )
        try:
            await asyncio.wait_for(done.wait(), 3)
        finally:
            withdraw()
        return self.proc("touch")(future, 0)

    def test_same_direct_body_with_and_without_futures(self):
        plain = Compiler()
        plain.bootstrap()
        source = "(define (test n f) (if (= n 0) 'done (f (- n 1))))"

        def body(compiler):
            tree = ast.parse(compiler.run(source))
            return ast.dump(next(n for n in tree.body if isinstance(n, ast.FunctionDef)))

        self.assertEqual(body(plain), body(self.compiler))

    def test_scheduler_classification_survives_lazy_lowering(self):
        self.compiler.run("""
          (define (make n) (lambda (x) (+ n x)))
          (define (indirect f) (f 1))
        """)
        leaf = self.env["make"](41)
        indirect = self.env["indirect"]
        with patch("ocotillo.lang.cooperative.lower", side_effect=AssertionError):
            self.assertFalse(host.scheduler_required(leaf))
            self.assertTrue(host.scheduler_required(indirect))
            self.assertTrue(host.scheduler_required(lambda: 42))
        self.assertEqual(host.Machine(indirect, leaf).advance().value, 42)
        self.assertFalse(host.scheduler_required(leaf))
        self.assertTrue(host.scheduler_required(indirect))

    async def test_direct_entry_and_python_callback(self):
        with patch("ocotillo.lang.cooperative.lower", side_effect=AssertionError):
            self.compiler.run("(define (direct p x) (p x))")
            self.assertEqual(self.env["direct"](lambda x: x + 1, 41), 42)
        fn = await self.result(self.launch("(let ((n 41)) (lambda (x) (+ n x)))"))
        self.assertEqual(fn(1), 42)
        self.assertEqual(host.Machine(fn, 1).advance().value, 42)

    async def test_no_replay_mutable_capture_and_owner(self):
        self.env["owner"] = threading.get_ident
        self.compiler.run("""
          (define (read fn) (+ 1 (fn)))
          (define (apply-it f) (apply read (list f)))
        """)
        future = self.launch("""
          (let ((n 1))
            (record (lambda (value) (set! n value)))
            (let ((v (apply-it (lambda () (await job)))))
              (record (owner)) (+ n v)))
        """)
        await asyncio.sleep(0)
        self.assertFalse(self.proc("future-ready?")(future))
        self.assertEqual(len(self.seen), 1)
        self.seen[0](2)
        await asyncio.to_thread(self.state.publish, lambda: 39)
        self.assertEqual(await self.result(future), 42)
        self.assertEqual(self.seen[1:], [threading.get_ident()])

    async def test_parameter_cells_and_independent_children(self):
        future = self.launch("""
          (parameterize ((p 40))
            (let ((child (async (await job) (p))))
              (p 2)
              (+ (await child) (p))))
        """)
        await asyncio.sleep(0)
        self.assertEqual(self.env["p"](), 0)
        self.state.publish(lambda: True)
        self.assertEqual(await self.result(future), 42)
        self.assertEqual(self.env["p"](), 0)

    async def test_wait_all_map_values_and_aliases(self):
        self.compiler.run("(import (rename (only (ocotillo futures) await) (await get)))")
        future = self.launch("""
          (let ((all (await-all (list (async 10) job))))
            (map (lambda (x) (call-with-values
                (lambda () (get (async (values x 1)))) +)) all))
        """)
        await asyncio.sleep(0)
        self.state.publish(lambda: 41)
        self.assertEqual(list_to_py(await self.result(future))[0], [11, 42])

    async def test_dynamic_exit_and_guard(self):
        future = self.launch("""
          (guard (error (else (record error) 42))
            (dynamic-wind (lambda () (record 1))
                          (lambda () (await job))
                          (lambda () (record 2))))
        """)
        await asyncio.sleep(0)
        self.assertEqual(self.seen, [1])
        self.assertEqual(control.current_handlers(), ())
        self.state.publish(lambda: control.raise_(3))
        self.assertEqual(await self.result(future), 42)
        self.assertEqual(self.seen, [1, 2, 3])

    async def test_tail_receivers_share_one_escape_across_wait(self):
        self.compiler._run_direct("""
          (define (loop n)
            (call/cc (lambda (k)
              (if (= n 0) (k (await job)) (loop (- n 1))))))
        """)
        machine = host.Machine(self.env["loop"], 4096)
        parked = machine.advance()
        self.assertIsInstance(parked, host.Parked)
        self.assertLess(machine.max_depth, 10)
        self.state.publish(lambda: 42)
        self.assertEqual(parked.resume().value, 42)

    async def test_tail_and_escape_across_wait(self):
        self.compiler.run("""
          (define (a n) (if (= n 0) (await job) (b (- n 1))))
          (define (b n) (a n))
          (define (go) (call/cc (lambda (exit) (+ 5 (exit (a 20000))))))
        """)
        machine = host.Machine(self.env["go"])
        parked = machine.advance()
        self.assertIsInstance(parked, host.Parked)
        self.assertLess(machine.max_depth, 10)
        self.state.publish(lambda: 42)
        self.assertEqual(parked.resume().value, 42)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            parked.resume()

    async def test_cached_delegation_and_rebinding(self):
        self.compiler.run("""
          (define (inner n f) (if (< n 0) (await f) n))
          (define (outer n f) (+ 1 (inner n f)))
        """)
        outer = self.env["outer"]
        for _ in range(2):
            self.assertEqual(host.Machine(outer, 41, False).advance().value, 42)
        # Take the cold branch after the caller has specialized.
        state = host.Machine(outer, -1, self.env["job"]).advance()
        self.assertIsInstance(state, host.Parked)
        self.state.publish(lambda: 41)
        self.assertEqual(state.resume().value, 42)
        self.env["inner"] = lambda n, f: n * 2
        self.assertEqual(host.Machine(outer, 4, False).advance().value, 9)

    def test_record_accessor_rebound_to_suspending_procedure(self):
        self.compiler.run("""
          (define-record-type <box> (box value) box? (value unbox))
          (define (read-box b) (+ 1 (unbox b)))
          (define (replacement b) (await job))
        """)
        read = self.proc("read-box")
        box = self.proc("box")(41)
        self.assertEqual(host.Machine(read, box).advance().value, 42)
        self.assertIs(self.env["_Z_guard_unbox"], self.proc("unbox"))
        with self.assertRaisesRegex(TypeError, "unbox expected"):
            host.Machine(read, False).advance()
        self.env["unbox"] = self.proc("replacement")
        parked = host.Machine(read, box).advance()
        self.assertIsInstance(parked, host.Parked)
        self.state.publish(lambda: 22)
        self.assertEqual(parked.resume().value, 23)

    async def test_deep_non_tail_suspension(self):
        self.compiler.run("""
          (define (left n) (if (= n 0) (await job) (+ 1 (right (- n 1)))))
          (define (right n) (+ 1 (left n)))
        """)
        state = host.Machine(self.env["left"], 2500).advance()
        self.assertIsInstance(state, host.Parked)
        self.state.publish(lambda: 42)
        self.assertEqual(state.resume().value, 5042)

    async def test_timeout_and_withdrawal(self):
        future = self.launch("(await job 0.002 (lambda () (await (async 42))))")
        self.assertEqual(await self.result(future), 42)
        self.assertEqual(self.state.callbacks._pending, {})
        self.state.publish(lambda: 99)
        self.assertEqual(await self.result(future), 42)

    async def test_cancel_unwinds_once(self):
        tasks = []
        self.env["capture"] = lambda: tasks.append(asyncio.current_task())
        future = self.launch("""
          (dynamic-wind (lambda () (record 1) (capture))
                        (lambda () (await job)) (lambda () (record 2)))
        """)
        await asyncio.sleep(0)
        task, = tasks
        self.assertIsNot(task, asyncio.current_task())
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await self.result(future)
        self.assertEqual(self.seen, [1, 2])
        self.assertEqual(self.state.callbacks._pending, {})

    async def test_worker_and_immediate_synchronous_demand(self):
        self.env["owner"] = threading.get_ident
        self.assertEqual(self.proc("await")(self.launch("42")), 42)
        future = self.launch("(await (spawn (lambda () (owner))))")
        self.assertNotEqual(await self.result(future), threading.get_ident())

    async def test_pending_foreign_callback_cannot_block_loop(self):
        self.env["foreign"] = lambda thunk: thunk()
        future = self.launch("(foreign (lambda () (await job)))")
        with self.assertRaisesRegex(RuntimeError, "synchronous Python"):
            await self.result(future)
