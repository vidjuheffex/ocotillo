"""Persistent evaluation at library, foreign and event-loop boundaries."""

import asyncio
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ocotillo import Session, names
from ocotillo.lang.module import Compiler
from ocotillo.lang.python_cps import Entry, compile_module, evaluate_program
from ocotillo.runtime import control_runtime as control, cooperative
from ocotillo.runtime.srfi18_runtime import make_mutex


class DefaultTests(unittest.TestCase):
    source = """
        (import (scheme base))
        (define saved #f)
        (+ 100 (call/cc (lambda (k) (set! saved k) 0)))"""

    def test_compiler_and_session(self):
        compiler = Compiler()
        session = Session()
        for evaluate in (lambda code: compiler.evaluate_source(code, "<default>"), session.eval):
            self.assertEqual(evaluate(self.source), 100)
            self.assertEqual(evaluate("(saved 42)"), 142)
            self.assertEqual(evaluate("(saved 3)"), 103)

    def test_explicit_escape_only(self):
        session = Session(persistent=False)
        compiler = Compiler()
        for evaluate in (lambda code: compiler.evaluate_source(code, "<direct>", persistent=False),
                         session.eval):
            self.assertEqual(evaluate(self.source), 100)
            with self.assertRaises(control.ContinuationError):
                evaluate("(saved 42)")

    def test_interactive_submissions(self):
        for options in ([], ["--escape-only"]):
            result = subprocess.run(
                [sys.executable, "-m", "ocotillo", *options],
                input=self.source + "\n(saved 42)\n(saved 3)\n", text=True,
                capture_output=True, check=True, timeout=30)
            if options:
                self.assertIn("ContinuationError", result.stderr)
            else:
                self.assertIn("scm> 142", result.stdout)
                self.assertIn("scm> 103", result.stdout)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.directory = self.path / "example"
        self.directory.mkdir()
        (self.directory / "control.sld").write_text("""
          (define-library (example control)
            (export (rename take capture) resume visits via)
            (import (scheme base))
            (begin (define saved #f)
                   (define visits 0)
                   (define (take)
                     (set! visits (+ visits 1))
                     (call/cc (lambda (k) (set! saved k) 0)))
                   (define (resume x) (saved x))
                   (define-syntax via (syntax-rules () ((_) (take))))))""")
        (self.directory / "outer.sld").write_text("""
          (define-library (example outer)
            (import (prefix (example control) c:))
            (export (rename c:capture start) (rename c:resume again)
                    (rename c:visits count)))""")

    def test_default_file_and_embedded_library(self):
        program = self.path / "program.scm"
        program.write_text("""
          (import (scheme base) (scheme write) (example outer))
          (let ((n (+ 100 (start))))
            (if (= n 100) (again 42) (write n)))""")
        command = [sys.executable, "-m", "ocotillo", "--build-dir", str(self.path / "cache")]
        direct = subprocess.run([*command, "--escape-only", str(program)],
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(direct.returncode, 0)
        self.assertIn("ContinuationError", direct.stderr)
        for _ in range(2):
            result = subprocess.run([*command, str(program)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "142")
            session = Session(library_path=[self.path])
            self.assertEqual(session.eval("(import (example outer)) (+ 100 (start))"), 100)
            self.assertEqual(session.eval("(again 42)"), 142)
            self.assertEqual(session.eval("(again 3)"), 103)

    def test_callback_forwarding(self):
        source = Compiler().run("""
          (import (scheme base))
          (define (increment n) (+ n 1))
          (define (forward n) (increment n))
          (define (apply-one f) (f 1))
          (define (relay g) (apply-one g))""")
        fresh = {"__name__": "fresh"}
        exec(source, fresh)
        for name in ("increment", "forward"):
            self.assertFalse(hasattr(fresh[name], "_scheme_cps_factory"))
        for name in ("apply-one", "relay"):
            proc = fresh[names.munge(name)]
            self.assertIsInstance(proc._scheme_cps_factory[0], bytes)
            self.assertFalse(hasattr(proc, "_scheme_cps_entry"))

    def test_generated_callback_aliases(self):
        for body in ("(let* ((g f) (h g)) (+ 1 (h)))",
                     "(let ((g #f)) (set! g f) (+ 1 (g)))",
                     "(let ((g (if flag f #f))) (+ 1 (g)))"):
            with self.subTest(body=body):
                source = Compiler().run(f"""
                  (import (scheme base))
                  (define (relay f flag) {body})
                  (define (forward f) (relay f #t))""")
                fresh = {"__name__": "fresh"}
                exec(source, fresh)
                resumed = Compiler(fresh)
                self.assertEqual(resumed.evaluate_source("""
                  (define saved #f)
                  (+ 10 (forward (lambda () (call/cc (lambda (k) (set! saved k) 2)))))""",
                  "later"), 13)
                for value in (3, 31):
                    self.assertEqual(resumed.evaluate_source(f"(saved {value})", "later"), 11 + value)

    def test_reassigned_callback_target(self):
        source = Compiler().run("""
          (import (scheme base))
          (define (target x) (+ x 1))
          (define (relay x) (target x))
          (set! target (lambda (f) (f)))""")
        fresh = {"__name__": "fresh"}
        exec(source, fresh)
        resumed = Compiler(fresh)
        self.assertEqual(resumed.evaluate_source("""
          (define saved #f)
          (+ 2 (relay (lambda () (call/cc (lambda (k) (set! saved k) 0)))))""", "later"), 2)
        self.assertEqual(resumed.evaluate_source("(saved 40)", "later"), 42)

    def test_direct_record_access_and_deferred_callback(self):
        compiler = Compiler()
        generated = compiler.run("""
          (import (scheme base))
          (define-record-type cell (new value) cell? (value get put))
          (define (read-cell obj) (get obj))
          (define (write-cell obj x) (put obj x))
          (define (apply-two f) (+ 2 (f)))""")
        fresh = {"__name__": "fresh"}
        with patch("ocotillo.lang.python_cps.bind_entry",
                   side_effect=AssertionError("ordinary import bound a callback")):
            exec(generated, fresh)
            for env in (compiler.env, fresh):
                read = env[names.munge("read-cell")]
                write = env[names.munge("write-cell")]
                self.assertFalse(control.is_trampoline(read))
                self.assertFalse(control.is_trampoline(write))
                cell = env["new"](1)
                write(cell, 42)
                self.assertEqual(read(cell), 42)
                self.assertEqual(env[names.munge("apply-two")](lambda: 40), 42)
        # A later capturing caller must still get a resumable companion.
        resumed = Compiler(fresh)
        self.assertEqual(resumed.evaluate_source("""
          (define saved #f)
          (apply-two (lambda () (call/cc (lambda (k) (set! saved k) 0))))""", "later"), 2)
        proc = fresh[names.munge("apply-two")]
        entry = proc._scheme_cps_entry
        self.assertEqual(resumed.evaluate_source("(saved 40)", "later"), 42)
        self.assertEqual(resumed.evaluate_source("(apply-two (lambda () (call/cc (lambda (k) 6))))", "later"), 8)
        self.assertIs(proc._scheme_cps_entry, entry)

    def test_cached_alias_restores_nested_dynamic_context(self):
        (self.directory / "wrapped.sld").write_text("""
          (define-library (example wrapped)
            (export wrapped)
            (import (scheme base))
            (begin (define (wrapped f) (let ((alias f)) (+ 1 (alias))))))""")
        for _ in range(2):
            session = Session(library_path=[self.path])
            self.assertEqual(session.eval("""
              (import (example wrapped))
              (define saved #f)
              (define p (make-parameter 0))
              (define trace 0)
              (define (mark n) (set! trace (+ n (* 10 trace))))
              (dynamic-wind (lambda () (mark 1))
                (lambda ()
                  (parameterize ((p 40))
                    (with-exception-handler (lambda (x) (+ x (p)))
                      (lambda ()
                        (wrapped (lambda ()
                          (dynamic-wind (lambda () (mark 2))
                            (lambda ()
                              (raise-continuable
                                (call/cc (lambda (k) (set! saved k) 1))))
                            (lambda () (mark 3)))))))))
                (lambda () (mark 4)))"""), 42)
            for value in (3, 7):
                self.assertEqual(session.eval("trace"), 1234)
                self.assertEqual(session.eval("(p)"), 0)
                session.eval("(set! trace 0)")
                self.assertEqual(session.eval(f"(saved {value})"), 41 + value)
            self.assertEqual(session.eval("trace"), 1234)
            self.assertEqual(session.eval("(p)"), 0)

    def test_indirect_callback_on_repeated_library_load(self):
        (self.directory / "relay.sld").write_text("""
          (define-library (example relay)
            (export relay)
            (import (scheme base))
            (begin (define (relay fs) (let ((f (vector-ref fs 0))) (+ 2 (f))))))""")

        def check():
            session = Session(library_path=[self.path])
            session.eval("""
              (import (example relay))
              (define saved #f)
              (define fs (vector (lambda ()
                (call/cc (lambda (k) (set! saved k) 0)))))""")
            self.assertEqual(session.eval("(+ 10 (relay fs))"), 12)
            self.assertEqual(session.eval("(saved 30)"), 42)
            self.assertEqual(session.eval("(saved 8)"), 20)

        check()
        with patch("ocotillo.lang.module.compile_library",
                   side_effect=AssertionError("warm import recompiled")):
            check()

    def test_callback_on_repeated_library_load(self):
        (self.directory / "callback.sld").write_text("""
          (define-library (example callback)
            (export add-two)
            (import (scheme base))
            (begin (define (add-two f) (+ 2 (f)))))""")

        def check():
            session = Session(library_path=[self.path])
            self.assertEqual(session.eval("""
              (import (example callback))
              (define saved #f)
              (+ 10 (add-two (lambda ()
                (call/cc (lambda (k) (set! saved k) 0)))))"""), 12)
            self.assertEqual(session.eval("(saved 30)"), 42)
            self.assertEqual(session.eval("(saved 8)"), 20)

        check()
        with patch("ocotillo.lang.module.compile_library",
                   side_effect=AssertionError("warm import recompiled")):
            check()

    def test_generated_generator_borrows_resumers_handler(self):
        source = """
          (import (scheme base) (srfi 158))
          (define (run)
            (define saved #f)
            (define g
              (make-coroutine-generator
                (lambda (yield)
                  (yield 0)
                  (call/cc (lambda (k) (set! saved k) (yield (raise-continuable 'question)))))))
            (g)
            (with-exception-handler (lambda (x) 42) (lambda () (g))))"""
        compiler = Compiler()
        generated = compiler.run(source)
        self.assertEqual(compiler.env["run"](), 42)
        fresh = {"__name__": "fresh"}
        exec(generated, fresh)
        self.assertEqual(fresh["run"](), 42)

    def test_generated_generator_escapes_to_waiting_caller(self):
        source = """
          (import (scheme base) (srfi 158))
          (define (run)
            (let* ((exit #f)
                   (g (make-coroutine-generator
                        (lambda (yield) (yield 2) (exit 40))))
                   (a (g)))
              (+ a (call/cc (lambda (k) (set! exit k) (g))))))"""
        compiler = Compiler()
        generated = compiler.run(source)
        self.assertEqual(compiler.env["run"](), 42)
        fresh = {"__name__": "fresh"}
        exec(generated, fresh)
        self.assertEqual(fresh["run"](), 42)

    def test_fresh_generated_globals_and_initializer_suffix(self):
        compiler = Compiler()
        generated = compiler.run("""
            (import (scheme base))
            (define saved #f)
            (define x (call/cc (lambda (k) (set! saved k) 0)))
            (define label '(kept . 42))
            (define result (+ x (cdr label)))""")
        code = compile(generated, "generated.py", "exec")
        a, b = {"__name__": "a"}, {"__name__": "b"}
        exec(code, a)
        exec(code, b)
        for n in (10, 0, 5):
            a["saved"](n)
            self.assertEqual(a["result"], 42 + n)
            self.assertEqual(b["result"], 42)

    def test_selection_through_reexport(self):
        env, selected = compile_module("""
            (import (scheme base) (example outer))
            (define (calculate) (+ 100 (start)))
            (define (unrelated x) (+ 1 x))""", library_path=[self.path])
        self.assertEqual(selected, {"calculate"})
        failures = Compiler(env).evaluate_source("""
            (import (srfi 64))
            (test-begin "library capture")
            (define runner (test-runner-current))
            (test-equal 100 (calculate))
            (test-equal 142 (again 42))
            (test-equal 103 (again 3))
            (test-equal 1 count)
            (test-equal 42 (unrelated 41))
            (test-end "library capture")
            (test-runner-fail-count runner)""", "<library checks>", persistent=False)
        self.assertEqual(failures, 0)

    def test_selected_macro_keeps_callers_pending_addition(self):
        env, selected = compile_module("""
          (import (scheme base) (only (example control) via resume))
          (define (take) 99)
          (define (go) (+ 100 (via)))""", library_path=[self.path])
        self.assertEqual(selected, {"go"})
        self.assertEqual(env["go"](), 100)
        self.assertEqual(env["resume"](42), 142)

    def test_persistent_alias_keeps_library_globals(self):
        env, selected = compile_module("""
          (import (scheme base) (example control))
          (define alias capture)
          (define (go) (+ 100 (alias)))""", library_path=[self.path])
        self.assertEqual(selected, {"go"})
        self.assertEqual(env["go"](), 100)
        self.assertEqual(env["resume"](42), 142)

    def test_hygienic_macro_and_repeat_evaluation(self):
        compiler = Compiler()
        result = compiler.evaluate_source("""
          (import (scheme base) (only (example control) via resume visits))
          (define (take) 99)
          (define (go) (+ 100 (via)))
          (let ((x (go))) (if (= x 100) (resume 42) x))""",
          "<program>", persistent=True, library_path=[self.path])
        self.assertEqual(result, 142)
        self.assertEqual(compiler.evaluate_source("(resume 5)", "<next>", persistent=True), 105)
        self.assertEqual(compiler.env["visits"], 1)
        self.assertEqual(evaluate_program("(import (example control)) visits",
                                         library_path=[self.path]), 0)

    def test_renamed_control_and_initializer(self):
        env, selected = compile_module("""
          (import (rename (scheme base) (call/cc save)))
          (define saved #f)
          (define (go) (+ 2 (save (lambda (k) (set! saved k) 0))))""")
        self.assertIn("go", selected)
        self.assertEqual(env["go"](), 2)
        self.assertEqual(env["saved"](40), 42)

    def test_failed_library_does_not_poison_registry(self):
        library = self.directory / "bad.sld"
        library.write_text("(define-library (example bad) (import (example bad)))")
        compiler = Compiler()
        with self.assertRaises(ImportError):
            compiler.evaluate_source("(import (example bad))", "<program>",
                                     persistent=True, library_path=[self.path])
        library.write_text("""(define-library (example bad)
            (import (scheme base)) (export n) (begin (define n 42)))""")
        self.assertEqual(compiler.evaluate_source("(import (example bad)) n", "<again>",
                                                  persistent=True), 42)

    def test_library_initializer_resumes_only_its_scheme_suffix(self):
        (self.directory / "init.sld").write_text("""
          (define-library (example init)
            (import (scheme base)) (export saved visits result before)
            (begin (define before (list 0))
                   (define saved #f)
                   (define visits 0)
                   (define result (+ 10 (call/cc (lambda (k) (set! saved k) 2))))
                   (set! visits (+ visits 1))))""")
        # A cold compile and a fresh import of the cached module must agree.
        for _ in range(2):
            session = Session(library_path=[self.path])
            self.assertEqual(session.eval("""
                (import (scheme base) (example init))
                (define first before)
                (+ 100 result)"""), 112)
            for i, value in enumerate((32, 9), start=2):
                session.eval(f"(saved {value})")
                self.assertEqual(session.eval("result"), 10 + value)
                self.assertEqual(session.eval("visits"), i)
                self.assertTrue(session.eval("(eq? first before)"))
                self.assertEqual(session.eval("(import (example init)) visits"), i)


class HostTests(unittest.TestCase):
    def setUp(self):
        self.compiler = Compiler()
        self.env = self.compiler.env
        self.evaluate("(import (scheme base))")

    def evaluate(self, source):
        return self.compiler.evaluate_source(source, "<host>", persistent=True)

    def test_ordinary_compilation_retains_pure_guard_until_redefinition(self):
        from benchmarks.shared_cps.compare import COLD
        self.evaluate(COLD)
        run = self.env["run"]
        self.assertIsNotNone(run.direct)
        self.assertEqual(run(), 39000)
        self.assertEqual(self.env["left"](-1), 1)
        self.assertEqual(self.env["saved"](42), 42)
        self.evaluate("(define (left n) 1)")
        self.assertEqual(run(), 500)

    def test_return_replays_only_the_initializer_suffix(self):
        events = []
        self.env["record"] = events.append
        self.assertEqual(self.evaluate("""
          (record 1)
          (define saved #f)
          (define x (call/cc (lambda (k) (set! saved k) 2)))
          (record x)
          (define (inc x) (+ x 1))
          (inc x)"""), 3)
        self.assertEqual(self.evaluate("(saved 41)"), 42)
        self.assertEqual(self.env["saved"](4), 5)
        self.assertEqual(events, [1, 2, 41, 4])

    def test_prebound_data_stays_direct(self):
        self.evaluate("""
          (define builders (vector (lambda (x) (+ 1 x))))
          (define points (make-vector 6144 42))
          (define ring (list points))
          (set-cdr! ring ring)""")
        self.evaluate("""
          (define (point n) (vector-ref (car ring) n))
          (define (answer) ((vector-ref builders 0) (point 0)))""")
        self.assertNotIsInstance(self.env["answer"], Entry)
        self.assertEqual(self.evaluate("(answer)"), 43)

    def test_stored_callback_connects_a_later_consumer(self):
        prefix = """
          (define saved #f)
          (define (grab) (call/cc (lambda (k) (set! saved k) 0)))
          (define fs (vector #f))"""
        source = """
          (vector-set! fs 0 grab)
          (+ 10 ((vector-ref fs 0)))"""
        for split in (False, True):
            with self.subTest(split=split):
                if split:
                    self.evaluate(prefix)
                self.assertEqual(self.evaluate(source if split else prefix + source), 10)
                self.assertEqual(self.evaluate("(saved 32)"), 42)

    def test_callback_container_from_earlier_submission(self):
        self.evaluate("""
          (define saved #f)
          (define (grab) (call/cc (lambda (k) (set! saved k) 0)))
          (define fs (list grab))
          (define (through fs) (+ 10 ((car fs))))""")
        for call in ("(through fs)", "(+ 10 (let ((f (car fs))) (f)))"):
            with self.subTest(call=call):
                self.assertEqual(self.evaluate(f"(+ 100 {call})"), 110)
                self.assertEqual(self.evaluate("(saved 32)"), 142)
                self.assertEqual(self.evaluate("(saved 1)"), 111)

    def test_callback_through_earlier_direct_definition(self):
        self.evaluate("(define (twice f) (+ 2 (f)))")
        self.assertEqual(self.evaluate("""
          (define saved #f)
          (+ 10 (twice (lambda () (call/cc (lambda (k) (set! saved k) 0)))))"""), 12)
        self.assertEqual(self.env["saved"](30), 42)
        self.assertEqual(self.env["saved"](8), 20)

    def test_syntax_between_initializer_and_return(self):
        self.assertEqual(self.evaluate("""
          (define saved #f)
          (define x (call/cc (lambda (k) (set! saved k) 0)))
          (define-syntax plus-two (syntax-rules () ((_ x) (+ x 2))))
          (plus-two x)"""), 2)
        self.assertEqual(self.env["saved"](40), 42)
        self.assertIsNone(self.evaluate("""
          12 (define-syntax answer (syntax-rules () ((_) 42)))"""))

    def test_host_returns_and_scheme_reentry(self):
        calls = []
        self.env["host"] = lambda x: calls.append(x) or x + 1
        self.assertEqual(self.evaluate("""
          (define saved #f)
          (+ 1 (host (call/cc (lambda (k) (set! saved k) 40))))"""), 42)
        self.assertEqual(self.env["saved"](50), 52)
        self.assertEqual(calls, [40, 50])

    def test_python_calls_scheme_and_cannot_reconstruct_callback(self):
        self.env["host"] = lambda f: sorted([3, 1, 2], key=f)[0]
        self.assertEqual(self.evaluate("""
          (define saved #f)
          (host (lambda (x)
                  (call/cc (lambda (k) (set! saved k) (- 0 x)))))"""), 3)
        with self.assertRaisesRegex(control.ContinuationError, "foreign"):
            self.env["saved"](2)

    def test_jump_out_of_callback_is_rejected(self):
        self.env["host"] = lambda callback: callback()
        result = self.evaluate("""
          (guard (e ((error-object? e) 42))
            (call/cc (lambda (exit) (host (lambda () (exit 9))))))""")
        self.assertEqual(result, 42)

    def test_host_error_unwinds_and_restores(self):
        def fail():
            raise ValueError("host error")

        self.env["host"] = fail
        result = self.evaluate("""
          (define p (make-parameter 2))
          (define last 0)
          (guard (e ((error-object? e) (+ last (p))))
            (parameterize ((p 40))
              (dynamic-wind (lambda () 0) (lambda () (host))
                (lambda () (set! last (p))))))""")
        self.assertEqual(result, 42)
        self.assertEqual(control.current_handlers(), ())

    def test_thread_boundary(self):
        saved = self.evaluate("(call/cc (lambda (k) k))")
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.assertRaisesRegex(control.ContinuationError, "thread"):
                pool.submit(saved, 42).result(timeout=5)
        self.assertEqual(saved(42), 42)


class CooperativeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.compiler = Compiler()
        self.env = self.compiler.env
        self.evaluate("""
          (import (scheme base) (srfi 290)
                  (only (ocotillo future core) make-pending-future))
          (define p (make-parameter 0))
          (define saved #f)""")
        self.state = cooperative._Outcome()
        self.env["job"] = self.proc("make-pending-future")(
            False, make_mutex(), True, self.state.wait, self.state.callbacks.register
        )
        self.trace = []
        self.env["record"] = self.trace.append

    def proc(self, name):
        return self.env[names.munge(name)]

    def evaluate(self, source):
        return self.compiler.evaluate_source(source, "<task>", persistent=True)

    async def result(self, future):
        loop = asyncio.get_running_loop()
        done = asyncio.Event()
        withdraw = self.proc("future-on-ready!")(
            future, lambda _: loop.call_soon_threadsafe(done.set))
        try:
            await asyncio.wait_for(done.wait(), 3)
        finally:
            withdraw()
        return self.proc("touch")(future, 0)

    async def test_persistent_return_across_one_shot_wait(self):
        future = self.evaluate("""
          (async
            (parameterize ((p 40))
              (dynamic-wind (lambda () (record (p)))
                (lambda ()
                  (let ((n (call/cc (lambda (k) (set! saved k) 0))))
                    (let ((v (await job)))
                      (if (< n 2) (saved (+ n 1)) (+ (p) (+ n v))))))
                (lambda () (record (+ 1 (p)))))))""")
        await asyncio.sleep(0)
        self.assertEqual(self.trace, [40])
        self.assertFalse(self.proc("future-ready?")(future))
        self.assertEqual(self.env["p"](), 0)
        self.assertEqual(control.current_handlers(), ())
        self.state.publish(lambda: 0)
        self.assertEqual(await self.result(future), 42)
        self.assertEqual(self.trace, [40, 41])
        with self.assertRaisesRegex(control.ContinuationError, "task"):
            self.env["saved"](1)

    async def test_globals_after_wait_is_calling_module(self):
        future = self.evaluate("(async (await job) (globals))")
        await asyncio.sleep(0)
        self.state.publish(lambda: 1)
        self.assertIs(await self.result(future), self.env)

    async def test_failed_wait_delivers_to_restored_guard(self):
        future = self.evaluate("""
          (async
            (guard (e (else (record e) 42))
              (dynamic-wind (lambda () (record 1))
                (lambda () (await job)) (lambda () (record 2)))))""")
        await asyncio.sleep(0)
        self.assertEqual(control.current_handlers(), ())
        self.state.publish(lambda: control.raise_(3))
        self.assertEqual(await self.result(future), 42)
        self.assertEqual(self.trace, [1, 2, 3])

    async def test_cancel_unwinds_once(self):
        tasks = []
        self.env["capture"] = lambda: tasks.append(asyncio.current_task())
        future = self.evaluate("""
          (async
            (dynamic-wind (lambda () (record 1) (capture))
              (lambda () (await job)) (lambda () (record 2))))""")
        await asyncio.sleep(0)
        task, = tasks
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await self.result(future)
        self.assertEqual(self.trace, [1, 2])
        self.assertEqual(self.state.callbacks._pending, {})

    async def test_no_suspension_through_synchronous_python(self):
        self.env["host"] = lambda f: f()
        future = self.evaluate("(async (host (lambda () (await job))))")
        with self.assertRaisesRegex(RuntimeError, "synchronous Python"):
            await self.result(future)
