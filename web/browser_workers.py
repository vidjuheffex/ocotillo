"""Web Worker transport for the browser REPL's isolated Scheme calls."""

import asyncio
import json

import js
from pyodide.ffi import to_js

from browser_console import _scheme_packages
from ocotillo.runtime.workers import _invoke


class WebWorkers:
    """The runtime dispatcher owns the queue and bounds concurrent calls."""

    def __init__(self):
        if not hasattr(js, "Worker"):
            raise RuntimeError("this browser cannot create nested Web Workers")
        self.packages = tuple(_scheme_packages().archives.items())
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
        worker = self.idle.pop() if self.idle else js.ocotilloWorker(to_js(self.packages))
        try:
            reply = await worker.callExport(json.dumps(spec), export, to_js(payload))
            result = (True, bytes(reply.data.to_py())) if reply.ok else (False, reply.data)
        except BaseException:
            worker.close()
            raise
        if self.closed:
            worker.close()
        else:
            self.idle.append(worker)
        return result

    def shutdown(self, wait=True):
        # The dispatcher continues to own all outstanding results. Busy
        # workers close themselves after posting their final reply.
        self.closed = True
        for worker in self.idle:
            worker.close()
        self.idle.clear()


def initialize(packages):
    # Verify against this child's pinned catalog, even for a warm parent.
    _scheme_packages().mount({name: bytes(blob) for name, blob in packages.to_py()})


async def invoke(spec, export, payload):
    # As in the console, enter Python through an async task so that the
    # exported procedure can itself suspend for Fetch or a future.
    ok, data = _invoke(tuple(json.loads(spec)), export, bytes(payload.to_py()))
    return to_js([ok, data])
