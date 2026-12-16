// Load as a script or import this file for its OcotilloWorkers global.
// One outstanding call per dedicated child, on a private, trusted channel.
globalThis.OcotilloWorkers = (() => {
  function channel(child, initial) {
    return {
      exchange(packet) {
        return new Promise((resolve, reject) => {
          function finish(callback, value) {
            child.onmessage = child.onerror = null;
            child.removeEventListener("messageerror", invalidReply);
            callback(value);
          }
          child.onerror = (event) => {
            event.preventDefault();
            finish(reject, new Error(event.message || "Worker failed"));
          };
          const invalidReply = () => finish(reject, new Error("Invalid worker reply"));
          child.addEventListener("messageerror", invalidReply);
          child.onmessage = ({ data }) => {
            if (Array.isArray(data) && data.length === 2 &&
                (typeof data[0] === "boolean" || (data[0] === "startup" && typeof data[1] === "string"))) {
              finish(resolve, data);
            } else {
              finish(reject, new Error(data?.error || "Invalid worker reply"));
            }
          };
          try {
            child.postMessage({ initial, packet });
          } catch (error) {
            finish(reject, error);
          }
          initial = undefined;
        });
      },
      close() { child.terminate(); },
    };
  }

  // Snapshot host state once per pool. Start children only as slots are used.
  function registerWorkerFactory(py, createWorker, snapshot = () => undefined, { startupRetries = 0 } = {}) {
    if (typeof createWorker !== "function" || typeof snapshot !== "function") {
      throw new TypeError("Expected a worker factory and optional snapshot function");
    }
    if (!Number.isSafeInteger(startupRetries) || startupRetries < 0) {
      throw new RangeError("startupRetries must be a nonnegative safe integer");
    }
    const adapter = py.pyimport("ocotillo.browser_workers");
    try {
      adapter.register_worker_factory((size) => {
        const initial = structuredClone(snapshot(size));
        return () => channel(createWorker(size), initial);
      }, startupRetries);
    } finally {
      adapter.destroy();
    }
  }

  // Register synchronously, before the first message can arrive. The host
  // mounts its own files and returns its initialized Pyodide interpreter.
  function serveWorker(load) {
    let ready;
    self.onmessage = async ({ data: { initial, packet } }) => {
      let adapter;
      try {
        ready ??= Promise.resolve(load(initial)).then(py => py.pyimport("ocotillo.browser_workers"));
        adapter = await ready;
      } catch (error) {
        // Only this reply guarantees that invocation never began.
        self.postMessage(["startup", String(error)]);
        return;
      }
      try {
        self.postMessage(await adapter.invoke_packed.callPromising(packet));
      } catch (error) {
        self.postMessage({ error: String(error) });
      }
    };
  }

  return { registerWorkerFactory, serveWorker };
})();
