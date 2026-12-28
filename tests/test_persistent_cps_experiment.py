"""Persistent and native-only compiler experiments, not production features."""

import asyncio
import threading
import unittest
from pathlib import Path

from experiments.compiled_cps import compile_compiled, run_task
from experiments.native_coroutines import compile_native
from experiments.persistent_cps import Suspended, Unsupported, compile_persistent, run
from experiments.selective_cps import new_compiler
from ocotillo import names
from ocotillo.runtime.pairs import scheme_list


class PersistentTests(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()

    def proc(self, name):
        return self.c.env[names.munge(name)]

    def compile(self, source):
        return compile_persistent(self.c, source)

    def test_multishot_shared_mutable_locations(self):
        self.compile("""
          (define saved #f)
          (define (capture)
            (let ((x 0))
              (let ((n (call/cc (lambda (k) (set! saved k) 1))))
                (set! x (+ x n))
                x)))
          (define (jump k n) (+ 100 (k n)))
        """)
        self.assertEqual(self.proc("capture")(), 1)
        k = self.proc("saved")
        self.assertEqual(self.proc("jump")(k, 2), 3)
        self.assertEqual(k(3), 6)
        self.assertIs(self.proc("saved"), k)

    def test_nested_non_tail_and_alias(self):
        self.c.run("(define capture-cc call/cc)")
        self.compile("""
          (define saved #f)
          (define (inner) (+ 1 (capture-cc (lambda (k) (set! saved k) 10))))
          (define (outer) (* 2 (inner)))
        """)
        self.assertEqual(self.proc("outer")(), 22)
        self.assertEqual(self.proc("saved")(20), 42)
        self.assertEqual(self.proc("saved")(30), 62)

    def test_multiple_values(self):
        self.compile("""
          (define saved #f)
          (define (capture)
            (call-with-values
              (lambda () (call/cc (lambda (k) (set! saved k) (values 1 2))))
              list))
        """)
        self.assertEqual(self.proc("capture")(), scheme_list(1, 2))
        k = self.proc("saved")
        self.assertEqual(k(), ())
        self.assertEqual(k(3, 4, 5), scheme_list(3, 4, 5))

    def test_wind_exits_and_reenters_on_each_invocation(self):
        self.compile("""
          (define saved #f)
          (define (capture log)
            (dynamic-wind
              (lambda () (log 'outer-in))
              (lambda ()
                (dynamic-wind
                  (lambda () (log 'inner-in))
                  (lambda () (+ 1 (call/cc (lambda (k) (set! saved k) 9))))
                  (lambda () (log 'inner-out))))
              (lambda () (log 'outer-out))))
        """)
        log = []
        self.assertEqual(self.proc("capture")(lambda x: log.append(names.demunge(str(x)))), 10)
        self.assertEqual(self.proc("saved")(19), 20)
        self.assertEqual(self.proc("saved")(29), 30)
        self.assertEqual(log, ["outer-in", "inner-in", "inner-out", "outer-out"] * 3)

    def test_nonlocal_wind_exit(self):
        self.compile("""
          (define (escape log)
            (call/cc
              (lambda (exit)
                (dynamic-wind
                  (lambda () (log 'in))
                  (lambda () (exit 42))
                  (lambda () (log 'out)))
                0)))
        """)
        log = []
        self.assertEqual(self.proc("escape")(lambda x: log.append(names.demunge(str(x)))), 42)
        self.assertEqual(log, ["in", "out"])

    def test_continuation_inside_map_preserves_prefix(self):
        self.compile("""
          (define saved #f)
          (define (capture)
            (map (lambda (x)
                   (if (= x 2)
                       (call/cc (lambda (k) (set! saved k) x))
                       x))
                 '(1 2 3)))
        """)
        self.assertEqual(self.proc("capture")(), scheme_list(1, 2, 3))
        self.assertEqual(self.proc("saved")(20), scheme_list(1, 20, 3))
        self.assertEqual(self.proc("saved")(30), scheme_list(1, 30, 3))

    def test_proper_mutual_tail_calls_and_apply(self):
        r = self.compile("""
          (define (even n) (if (= n 0) #t (odd (- n 1))))
          (define (odd n) (if (= n 0) #f (apply even (list (- n 1)))))
        """)
        self.assertTrue(self.proc("even")(100000))
        self.assertLessEqual(r.max_depth, 2)

    def test_named_let_locations(self):
        self.compile("""
          (define (collect n)
            (let loop ((i n) (acc '()))
              (if (= i 0) acc (loop (- i 1) (cons (lambda () i) acc)))))
        """)
        result = self.proc("collect")(3)
        self.assertEqual([result.car(), result.cdr.car(), result.cdr.cdr.car()], [1, 2, 3])

    def test_opaque_callback_cannot_capture_wrong_stack(self):
        self.compile("(define (f foreign) (foreign (lambda () (call/cc (lambda (k) k)))))")
        with self.assertRaisesRegex(Unsupported, "opaque Python"):
            self.proc("f")(lambda fn: fn())

    def test_normal_compilation_unchanged(self):
        self.compile("(define (selected x) (+ x 1))")
        generated = self.c.run("(define (normal x) (+ x 1))")
        self.assertNotIn("persistent", generated)
        self.assertEqual(self.proc("normal")(41), 42)

    def test_srfi64_multishot(self):
        self.compile("""
          (define saved #f)
          (define (selected x)
            (+ x (call/cc (lambda (k) (set! saved k) 1))))
        """)
        fixture = Path(__file__).parents[1] / "experiments/persistent_cps_checks.scm"
        self.c.run(fixture.read_text(), fixture)
        self.assertEqual(self.proc("persistent-fails"), 0)
        self.assertEqual(self.proc("persistent-passes"), 3)


class AsyncComparisons(unittest.IsolatedAsyncioTestCase):
    async def test_both_backends_suspend_and_resume_on_owner_thread(self):
        source = """
          (define (helper f) (+ 1 (await f)))
          (define (entry f update) (update (helper f)))
        """
        for kind in ("persistent", "native"):
            with self.subTest(kind=kind):
                c = new_compiler()
                if kind == "persistent":
                    runtime = compile_persistent(c, source)
                    async def execute(*args):
                        return await run(runtime, *args)
                else:
                    runtime = compile_native(c, source)
                    execute = runtime.invoke
                gate = threading.Event()
                self.addCleanup(gate.set)
                future = c.env["spawn"](lambda: 41 if gate.wait(5) else -1)
                seen = []
                owner = threading.get_ident()
                task = asyncio.create_task(execute(c.env["entry"], future,
                    lambda value: seen.append((value, threading.get_ident()))))
                await asyncio.sleep(0)
                self.assertFalse(task.done())
                self.assertFalse(seen)
                gate.set()
                await asyncio.wait_for(task, 2)
                self.assertEqual(seen, [(42, owner)])

    async def test_persistent_wait_one_shot_but_callcc_multishot(self):
        c = new_compiler()
        r = compile_persistent(c, "(define (entry f) (+ 1 (await f)))")
        gate = threading.Event()
        self.addCleanup(gate.set)
        future = c.env["spawn"](lambda: 41 if gate.wait(5) else -1)
        state = r.enter(c.env["entry"], future)
        self.assertIsInstance(state, Suspended)
        gate.set()
        await asyncio.to_thread(c.env["touch"], future)
        self.assertEqual(state.resume().value, 42)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            state.resume()

    async def test_native_tail_trampoline(self):
        c = new_compiler()
        r = compile_native(c, """
          (define (even n) (if (= n 0) #t (odd (- n 1))))
          (define (odd n) (if (= n 0) #f (even (- n 1))))
        """)
        self.assertTrue(await r.invoke(c.env["even"], 100000))


class CompiledPersistentTests(PersistentTests):
    """Run the existing semantic suite against the generated-block backend."""

    def compile(self, source):
        return compile_compiled(self.c, source, selective=False)


class SelectiveCompiledTests(unittest.TestCase):
    def setUp(self):
        self.c = new_compiler()

    def test_lexical_only_proof_preserves_stock_python(self):
        source = """
          (define (pure n) (let loop ((i n) (total 0))
            (if (= i 0) total (loop (- i 1) (+ total i)))))
          (define (leaf x) (let ((f (lambda (y) (+ y 1)))) (f x)))
          (define (entry f n) (+ (pure n) (await f)))
        """
        normal = new_compiler()
        normal.run(source)
        r = compile_compiled(self.c, source)
        self.assertEqual(r.routes, {"pure": "direct", "leaf": "direct", "entry": "compiled"})
        self.assertEqual(self.c.env["pure"](100000), 5000050000)
        self.assertEqual(self.c.env["leaf"](41), 42)
        self.assertEqual(self.c.env["pure"].__code__.co_code, normal.env["pure"].__code__.co_code)
        self.assertEqual(self.c.env["leaf"].__code__.co_code, normal.env["leaf"].__code__.co_code)
        self.assertIsNotNone(self.c.env["entry"].code.blocks)

    def test_unknown_globals_and_callbacks_never_assumed_direct(self):
        r = compile_compiled(self.c, """
          (define saved #f)
          (define (initial x) (+ x 1))
          (define target initial)
          (define (entry) (+ 10 (target 1)))
          (define (replacement x) (call/cc (lambda (k) (set! saved k) x)))
        """)
        self.assertEqual(r.routes["entry"], "compiled")
        self.assertEqual(r.routes["initial"], "direct")
        self.assertEqual(self.c.env["entry"](), 12)
        self.c.run("(set! target replacement)")
        self.assertEqual(self.c.env["entry"](), 11)
        self.assertEqual(self.c.env["saved"](32), 42)

    def test_assigned_lexical_procedure_is_not_proven_direct(self):
        r = compile_compiled(self.c, """
          (define saved #f)
          (define (entry)
            (let ((f (lambda (x) x)))
              (set! f (lambda (x) (call/cc (lambda (k) (set! saved k) x))))
              (+ 10 (f 1))))
        """)
        self.assertEqual(r.routes["entry"], "compiled")
        self.assertEqual(self.c.env["entry"](), 11)
        self.assertEqual(self.c.env["saved"](32), 42)

    def test_call_free_callback_can_cross_opaque_python_boundary(self):
        r = compile_compiled(self.c, "(define (entry cb) (+ 1 (cb (lambda (x) (+ x 1)))))")
        self.assertEqual(self.c.env["entry"](lambda fn: fn(40)), 42)
        self.assertEqual(r.max_depth, 0)

    def test_ordinary_non_tail_calls_materialize_no_frames(self):
        r = compile_compiled(self.c, "(define (entry cb) (+ (cb 20) (cb 22)))")
        self.assertEqual(self.c.env["entry"](lambda x: x), 42)
        self.assertEqual(r.max_depth, 0)


class CompiledAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_nested_async_on_owner_thread_and_parameter_snapshot(self):
        c = new_compiler()
        c.run("(define p (make-parameter 0))")
        r = compile_compiled(c, """
          (define (helper f) (+ 1 (await f)))
          (define (entry report)
            (let ((job (async (report (p) (helper (async 41))))))
              (p 9)
              (await job)))
        """, cooperative_spawn=True)
        owner = threading.get_ident()
        log = []
        self.assertEqual(await run_task(r, c.env["entry"],
                         lambda value, answer: (log.append((value, answer, threading.get_ident())), answer)[1],
                         bindings=[(c.env["p"], 1)]), 42)
        self.assertEqual(log, [(1, 42, owner)])
        self.assertEqual(c.env["p"](), 0)

    async def test_pending_branch_resumes_and_multi_shot_survives(self):
        c = new_compiler()
        r = compile_compiled(c, """
          (define saved #f)
          (define (entry f)
            (+ 1 (if 0
                     (+ (await f) (call/cc (lambda (k) (set! saved k) 2)))
                     0)))
        """)
        gate = threading.Event()
        self.addCleanup(gate.set)
        future = c.env["spawn"](lambda: 39 if gate.wait(5) else -1)
        state = r.enter(c.env["entry"], future)
        self.assertIsInstance(state, Suspended)
        gate.set()
        await asyncio.to_thread(c.env["touch"], future)
        self.assertEqual(state.resume().value, 42)
        self.assertEqual(c.env["saved"](3), 43)
        self.assertEqual(c.env["saved"](4), 44)
        with self.assertRaisesRegex(RuntimeError, "already resumed"):
            state.resume()

    async def test_cancellation_of_wait_does_not_cancel_shared_future(self):
        c = new_compiler()
        r = compile_compiled(c, "(define (entry f) (+ 1 (await f)))")
        gate = threading.Event()
        self.addCleanup(gate.set)
        future = c.env["spawn"](lambda: 41 if gate.wait(5) else -1)
        task = asyncio.create_task(run_task(r, c.env["entry"], future))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        gate.set()
        self.assertEqual(await asyncio.wait_for(run_task(r, c.env["entry"], future), 2), 42)
