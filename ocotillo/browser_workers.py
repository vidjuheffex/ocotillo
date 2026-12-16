"""Browser pool adapter. The companion browser_workers.js owns the Worker channel."""

import asyncio
import json

from .runtime.workers import _invoke

_pool_factory = None


def register_worker_factory(pool_factory, startup_retries=0):
    """Register this interpreter's pool factory, or clear it with None.

    Called by OcotilloWorkers.registerWorkerFactory. Each new pool calls
    pool_factory(size) once for a private, lazy child factory.
    """
    if pool_factory is not None and not callable(pool_factory):
        raise TypeError("expected a browser worker pool factory")
    global _pool_factory
    _pool_factory = None if pool_factory is None else (pool_factory, startup_retries)


def invoke_packed(packet):
    """Run one trusted adapter packet in a child entered via callPromising."""
    from pyodide.ffi import to_js

    spec, export, payload = packet.to_py()
    ok, data = _invoke(tuple(json.loads(spec)), export, bytes(payload))
    return to_js([ok, data])


class _WebWorkers:
    """The runtime dispatcher owns admission, cancellation and publication."""

    def __init__(self, size):
        if _pool_factory is None:
            raise RuntimeError(
                "no browser worker host registered; call "
                "OcotilloWorkers.registerWorkerFactory before make-worker-pool"
            )
        factory, self.startup_retries = _pool_factory
        self.create = factory(size)
        self.idle = []
        self.pending = set()
        self.closed = False

    def submit(self, function, *args):
        assert function is _invoke
        task = asyncio.ensure_future(self.call(*args))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)
        return task

    async def call(self, spec, export, payload):
        from pyodide.ffi import to_js

        packet = to_js([json.dumps(spec), export, payload])
        attempts = self.startup_retries + 1
        for _ in range(attempts):
            try:
                worker = self.idle.pop() if self.idle else self.create()
            except Exception as error:
                # Construction failed before the packet could be sent.
                failure = str(error)
                continue
            try:
                reply = await worker.exchange(packet)
                ok, data = reply.to_py()
                if ok == "startup":
                    failure = data
                    worker.close()
                    continue
                result = (True, bytes(data)) if ok else (False, data)
            except BaseException:
                # A failed exchange may have run the export. Never replay it.
                worker.close()
                raise
            if self.closed:
                worker.close()
            else:
                self.idle.append(worker)
            return result

        unit = "attempt" if attempts == 1 else "attempts"
        raise RuntimeError(f"Worker startup failed after {attempts} {unit}: {failure}")

    def shutdown(self, wait=True):
        # The dispatcher may close admission with calls still in flight.
        # Busy children deliver their last reply before terminating.
        self.closed = True
        for worker in self.idle:
            worker.close()
        self.idle.clear()
