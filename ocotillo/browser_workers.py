"""Browser pool adapter. The companion browser_workers.js owns the Worker channel."""

import asyncio
import json

from .runtime.workers import _invoke

_pool_factory = None


def register_worker_factory(pool_factory):
    """Register this interpreter's pool factory, or clear it with None.

    Called by OcotilloWorkers.registerWorkerFactory. Each new pool calls
    pool_factory(size) once for a private, lazy child factory.
    """
    if pool_factory is not None and not callable(pool_factory):
        raise TypeError("expected a browser worker pool factory")
    global _pool_factory
    _pool_factory = pool_factory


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
        self.create = _pool_factory(size)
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

        worker = self.idle.pop() if self.idle else self.create()
        try:
            reply = await worker.exchange(to_js([json.dumps(spec), export, payload]))
            ok, data = reply.to_py()
            result = (True, bytes(data)) if ok else (False, data)
        except BaseException:
            worker.close()
            raise
        if self.closed:
            worker.close()
        else:
            self.idle.append(worker)
        return result

    def shutdown(self, wait=True):
        # The dispatcher may close admission with calls still in flight.
        # Busy children deliver their last reply before terminating.
        self.closed = True
        for worker in self.idle:
            worker.close()
        self.idle.clear()
