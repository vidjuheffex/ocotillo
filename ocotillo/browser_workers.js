// Load as a script in the page or with importScripts in a classic worker.
// One outstanding call per dedicated child, on a private, trusted channel.
globalThis.OcotilloWorkers = (() => {
  function channel(child, initial) {
    return {
      exchange(packet) {
        return new Promise((resolve, reject) => {
          function finish(callback, value) {
            child.onmessage = child.onerror = child.onmessageerror = null;
            callback(value);
          }
          child.onerror = (event) => {
            event.preventDefault();
            finish(reject, new Error(event.message || "Worker startup failed"));
          };
          child.onmessageerror = () => finish(reject, new Error("Invalid worker reply"));
          child.onmessage = ({ data }) => {
            if (Array.isArray(data) && data.length === 2 && typeof data[0] === "boolean") {
              finish(resolve, data);
            } else {
              finish(reject, new Error(data?.error || "Invalid worker reply"));
            }
          };
          child.postMessage({ initial, packet });
          initial = undefined;
        });
      },
      close() { child.terminate(); },
    };
  }

  // Snapshot host state once per pool. Start children only as slots are used.
  function registerWorkerFactory(py, createWorker, snapshot = () => undefined) {
    if (typeof createWorker !== "function" || typeof snapshot !== "function") {
      throw new TypeError("Expected a worker factory and optional snapshot function");
    }
    const adapter = py.pyimport("ocotillo.browser_workers");
    try {
      adapter.register_worker_factory((size) => {
        const initial = structuredClone(snapshot(size));
        return () => channel(createWorker(size), initial);
      });
    } finally {
      adapter.destroy();
    }
  }

  // Register synchronously, before the first message can arrive. The host
  // mounts its own files and returns its initialized Pyodide interpreter.
  function serveWorker(load) {
    let ready;
    self.onmessage = async ({ data: { initial, packet } }) => {
      try {
        ready ??= Promise.resolve(load(initial)).then(py => py.pyimport("ocotillo.browser_workers"));
        const adapter = await ready;
        self.postMessage(await adapter.invoke_packed.callPromising(packet));
      } catch (error) {
        self.postMessage({ error: String(error) });
      }
    };
  }

  return { registerWorkerFactory, serveWorker };
})();
