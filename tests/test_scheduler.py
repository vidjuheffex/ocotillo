"""A host adapter consisting solely of a queue and cancellable timers."""

import asyncio
import threading
import unittest
from collections import deque
from contextvars import ContextVar, copy_context
from unittest.mock import patch

from ocotillo import names
from ocotillo.lang.module import Compiler
from ocotillo.runtime.cooperative import _Outcome
from ocotillo.runtime.srfi18_runtime import make_mutex
from ocotillo.scheduler import ScheduledHandler, current_scheduler, use_scheduler


class Timer:
    def __init__(self, seconds, callback):
        self.seconds = seconds
        self.callback = callback
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


class Queue:
    def __init__(self):
        self.ready = deque()
        self.timers = []
        self.senders = []

    def call_soon(self, callback):
        self.ready.append(callback)

    def call_soon_threadsafe(self, callback):
        self.senders.append(threading.get_ident())
        self.ready.append(callback)

    def call_later(self, seconds, callback):
        timer = Timer(seconds, callback)
        self.timers.append(timer)
        return timer

    def tick(self):
        self.ready.popleft()()


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.queue = Queue()
        self.c = Compiler()
        self.c.run("""
          (import (scheme base) (srfi 290)
                  (only (ocotillo future core) make-pending-future))
        """)
        self.seen = []
        self.c.env["record"] = self.seen.append
        self.c.env["host"] = current_scheduler
        self.job = self.pending("job")
        self.other = self.pending("other")

    def pending(self, name):
        state = _Outcome()
        make = self.c.env[names.munge("make-pending-future")]
        self.c.env[name] = make(False, make_mutex(), True, state.wait, state.callbacks.register)
        return state

    def callback(self, body):
        self.c.run(f"(define (go) {body})")
        return self.c.env["go"]

    def test_scheme_adapter_methods_are_visible_to_the_host(self):
        self.c.run("""
          (import (ocotillo classes) (only builtins object))
          (define-class (adapter) (object)
            (methods
              (call-soon (callback) (enqueue callback))
              (call-soon-threadsafe (callback) (post callback))
              (call-later (seconds callback) (timer seconds callback))))
          (define scheduler (make-adapter))
        """)
        self.c.env.update(
            enqueue=self.queue.call_soon,
            post=self.queue.call_soon_threadsafe,
            timer=self.queue.call_later,
        )
        handler = ScheduledHandler(self.c.env["scheduler"])
        handler(self.callback("(record (await (async 42) 10))"))
        self.queue.tick()
        self.queue.tick()
        self.assertEqual(self.seen, [42])
        self.assertTrue(self.queue.timers[0].cancelled)

    def test_scheme_queue_receives_worker_notification(self):
        self.c.env["enqueue"] = self.queue.call_soon
        self.c.env["post"] = self.queue.call_soon_threadsafe
        self.c.env["arm"] = lambda delay, callback: self.queue.call_later(delay, callback).cancel
        self.c.run("""
          (import (ocotillo scheduler))
          (define host-queue (make-scheduler enqueue (lambda (f) (post f)) arm))
          (define (start)
            (with-scheduler host-queue
              (lambda ()
                (async (await job 5) (eq? host-queue (current-scheduler))))))
        """)
        result = self.c.env["start"]()
        self.queue.tick()
        worker = threading.Thread(target=lambda: self.job.publish(lambda: 42))
        worker.start()
        worker.join()
        self.assertEqual(self.queue.senders, [worker.ident])
        self.queue.tick()
        self.assertIs(self.c.env["touch"](result, 0), True)
        self.assertTrue(self.queue.timers[0].cancelled)
        self.assertIsNone(current_scheduler())

    def test_scheme_rebinding_preserves_host_worker_policy(self):
        self.c.run("(import (ocotillo scheduler))")
        self.c.env["thread"] = threading.get_ident
        callback = self.callback("""
          (with-scheduler (current-scheduler)
            (lambda () (async (thread))))
        """)
        with use_scheduler(self.queue, worker_producers=True):
            future = callback()
        self.assertFalse(self.queue.ready)
        self.assertNotEqual(self.c.env["touch"](future, 3), threading.get_ident())
        self.assertIsNone(current_scheduler())

    def test_scheme_binding_unwinds_when_host_disposes_handler(self):
        self.c.run("(import (ocotillo scheduler))")
        self.c.env["nested"] = nested = Queue()
        handler = ScheduledHandler(self.queue)
        handler(self.callback("""
          (dynamic-wind
            (lambda () (record (current-scheduler)))
            (lambda ()
              (with-scheduler nested
                (lambda () (record (current-scheduler)) (await job))))
            (lambda () (record (current-scheduler))))
        """))
        self.assertIsNone(current_scheduler())
        handler.close()
        self.assertEqual(self.seen, [self.queue, nested, self.queue])
        self.assertFalse(self.job.callbacks._pending)
        self.assertIsNone(current_scheduler())

    def test_scheduler_selection_and_thread_boundaries(self):
        self.assertIsNone(current_scheduler())
        seen = []
        with use_scheduler(self.queue):
            with self.assertRaises(ValueError), use_scheduler(Queue()):
                self.assertIsNot(current_scheduler(), self.queue)
                raise ValueError()
            self.assertIs(current_scheduler(), self.queue)
            context = copy_context()
            worker = threading.Thread(target=lambda: context.run(
                lambda: seen.append(current_scheduler())
            ))
            worker.start()
            worker.join()
        self.assertEqual(seen, [None])
        self.assertIsNone(current_scheduler())

    def test_native_loop_and_explicit_host(self):
        async def check():
            loop = asyncio.get_running_loop()
            self.assertIs(current_scheduler(), loop)
            with use_scheduler(self.queue):
                future = self.callback("(async (record (host)) (await (async 42)))")()
            self.assertIs(current_scheduler(), loop)
            await asyncio.sleep(0)
            self.assertEqual(self.seen, [])
            self.queue.tick()  # outer computation starts
            self.queue.tick()  # child completes
            self.queue.tick()  # parent resumes
            self.assertEqual(self.seen, [self.queue])
            self.assertEqual(self.c.env["touch"](future, 0), 42)
            self.assertIs(current_scheduler(), loop)

        asyncio.run(check())

    def test_synchronous_first_demand_runs_queued_body_once(self):
        with use_scheduler(self.queue):
            f = self.callback("(async (record 1) 42)")()
            self.assertEqual(self.c.env["touch"](f), 42)
        self.queue.tick()
        self.assertEqual(self.seen, [1])

    def test_handler_with_host_producer(self):
        handler = ScheduledHandler(self.queue)
        handler(self.callback("(record (await (async 42))) (record (host))"))
        self.assertEqual(self.seen, [])
        self.queue.tick()
        self.assertEqual(self.seen, [])
        self.queue.tick()
        self.assertEqual(self.seen, [42, self.queue])
        self.assertIsNone(current_scheduler())
        self.assertFalse(handler.pending)

    def test_nested_event_loop_during_batch_flush(self):
        def batch(step):
            self.seen.append("begin")
            step()
            if not self.job.result:
                self.job.publish(lambda: 42)
                self.queue.tick()
            self.seen.append("end")

        handler = ScheduledHandler(self.queue, batch=batch)
        handler(self.callback("(record (await job))"))
        self.assertEqual(self.seen, ["begin", "end", "begin", 42, "end"])
        self.assertFalse(handler.pending)

    def test_close_during_batch_flush(self):
        def batch(step):
            step()
            handler.close()

        handler = ScheduledHandler(self.queue, batch=batch)
        handler(self.callback("""
          (dynamic-wind (lambda () (record 1))
             (lambda () (await job 10) (record 'late))
             (lambda () (record (host))))
        """))
        self.job.publish(lambda: 42)
        self.assertEqual(self.seen, [1, self.queue])
        self.assertTrue(self.queue.timers[0].cancelled)
        self.assertFalse(handler.pending)
        self.assertFalse(self.queue.ready)
        self.assertIsNone(current_scheduler())

    def test_worker_delivery_and_cancellation_of_previous_timeout(self):
        handler = ScheduledHandler(self.queue)
        handler(self.callback("(record (await job 10)) (record (await other))"))
        first, = self.queue.timers
        self.assertEqual(first.seconds, 10)
        worker = threading.Thread(target=lambda: self.job.publish(lambda: 1))
        worker.start()
        worker.join()
        self.assertEqual(self.queue.senders, [worker.ident])
        self.assertEqual(self.seen, [])
        self.queue.tick()
        self.assertTrue(first.cancelled)
        first.callback()  # stale, already queued timer
        self.assertEqual(self.seen, [1])
        self.other.publish(lambda: 2)
        self.queue.tick()
        self.assertEqual(self.seen, [1, 2])
        self.assertFalse(handler.pending)

    def test_timeout_then_late_result(self):
        handler = ScheduledHandler(self.queue)
        handler(self.callback("(record (await job 1 (lambda () 7))) (record (await other))"))
        self.queue.timers[0].callback()
        self.assertEqual(self.seen, [7])
        self.job.publish(lambda: 0)
        self.assertFalse(self.queue.ready)
        self.other.publish(lambda: 42)
        self.queue.tick()
        self.assertEqual(self.seen, [7, 42])

    def test_host_context_and_disposal(self):
        label = ContextVar("label", default="outside")
        self.c.env["observe"] = lambda: self.seen.append((current_scheduler(), label.get()))
        handler = ScheduledHandler(self.queue)
        source = self.callback("""
          (dynamic-wind observe
             (lambda () (await job 20) (observe))
             observe)
        """)
        token = label.set("handler")
        handler(source)
        label.reset(token)
        self.job.publish(lambda: 42)
        handler.close()
        handler.close()
        self.queue.tick()
        self.assertEqual(self.seen, [(self.queue, "handler")] * 2)
        self.assertTrue(self.queue.timers[0].cancelled)
        self.assertIsNone(current_scheduler())
        self.assertEqual(label.get(), "outside")

    def test_failed_timer_setup_withdraws_and_unwinds(self):
        def fail(*_):
            raise RuntimeError("cannot arm timer")

        self.queue.call_later = fail
        handler = ScheduledHandler(self.queue)
        handler(self.callback("(guard (e (else (record 42))) (await job 1))"))
        self.assertEqual(self.seen, [42])
        self.assertEqual(self.job.callbacks._pending, {})
        self.assertFalse(handler.pending)


class RunAsyncioTests(unittest.TestCase):
    def setUp(self):
        self.c = Compiler()
        self.c.run("(import (scheme base) (only (ocotillo python) run-asyncio))")
        self.run_main = self.c.env[names.munge("run-asyncio")]

    def test_fresh_loop_and_shutdown(self):
        first = self.run_main(asyncio.get_running_loop)
        self.assertTrue(first.is_closed())
        second = self.run_main(current_scheduler)
        self.assertIsNot(first, second)
        self.assertTrue(second.is_closed())
        self.assertIsNone(current_scheduler())

    def test_host_loop_is_never_replaced(self):
        def check(expected):
            with self.assertRaisesRegex(RuntimeError, "active scheduler"):
                self.run_main(lambda: self.fail("must not call the thunk"))
            self.assertIs(current_scheduler(), expected)

        async def main():
            check(asyncio.get_running_loop())

        asyncio.run(main())
        with use_scheduler(Queue()) as scheduler:
            check(scheduler)

    def test_reject_browser_entry(self):
        with patch("sys.platform", "emscripten"), self.assertRaisesRegex(RuntimeError, "desktop"):
            self.run_main(lambda: self.fail("must not start a desktop loop"))

    def pending_job(self):
        self.c.run("(import (srfi 290) (only (ocotillo future core) make-pending-future))")
        state = _Outcome()
        make = self.c.env[names.munge("make-pending-future")]
        self.c.env["job"] = make(False, make_mutex(), True, state.wait, state.callbacks.register)
        return state

    def test_shutdown_unwinds_unfinished_children(self):
        state = self.pending_job()
        seen = []
        self.c.env["record"] = seen.append
        self.c.run("""
          (define (main)
            (async (dynamic-wind (lambda () (record 1))
                                 (lambda () (await job))
                                 (lambda () (record 3))))
            (await (async 42))
            (record 2))
        """)
        self.run_main(self.c.env["main"])
        self.assertEqual(seen, [1, 2, 3])
        self.assertFalse(state.callbacks._pending)
        state.publish(lambda: 42)  # no notification sent to the closed loop

    def test_cancellation_withdraws_and_unwinds_root(self):
        state = self.pending_job()
        seen = []
        self.c.env["record"] = seen.append
        self.c.env["cancel"] = lambda: asyncio.current_task().cancel()
        self.c.run("""
          (define (main)
            (dynamic-wind (lambda () (record 1))
                          (lambda () (cancel) (await job))
                          (lambda () (record 2))))
        """)
        with self.assertRaises(asyncio.CancelledError):
            self.run_main(self.c.env["main"])
        self.assertEqual(seen, [1, 2])
        self.assertEqual(state.callbacks._pending, {})
        self.assertIsNone(current_scheduler())
