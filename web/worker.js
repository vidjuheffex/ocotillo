importScripts("./pyodide/pyodide.js");

/** Forward UTF-8 output, including partial lines and split characters. */
function stream(type) {
  const decoder = new TextDecoder();
  return {
    write(bytes) {
      const text = decoder.decode(bytes, { stream: true });
      if (text) self.postMessage({ type, text });
      return bytes.length;
    },
  };
}

// Each private child receives one call at a time. Keep its interpreter
// warm between calls and discard it after a transport or bootstrap failure.
self.ocotilloWorker = (packages) => {
  const child = new Worker(new URL("?isolated", self.location.href));
  return {
    callExport(spec, name, payload) {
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
          if (data.error) finish(reject, new Error(data.error));
          else finish(resolve, data);
        };
        child.postMessage({ packages, spec, name, payload });
        packages = null; // Only the bootstrap needs the package snapshot.
      });
    },
    close() { child.terminate(); },
  };
};

async function loadRuntime() {
  const [py, response] = await Promise.all([
    loadPyodide({
      indexURL: new URL("./pyodide/", self.location.href).href,
    }),
    fetch(new URL("./scheme.zip", self.location.href)),
  ]);
  if (!response.ok) throw new Error(`Could not load scheme.zip (HTTP ${response.status})`);
  py.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/scheme" });
  py.runPython(`
import os, sys
sys.path.insert(0, "/scheme")
os.environ["OCOTILLO_PREBUILT"] = "/scheme"
`);
  py.setStdin({ stdin: () => null });
  return py;
}

async function start() {
  const py = await loadRuntime();
  py.setStdout(stream("stdout"));
  py.setStderr(stream("stderr"));
  const push = py.runPython(`
from browser_console import start_console
start_console()
`);

  self.onmessage = async ({ data: source }) => {
    try {
      const more = await push(source);
      py.runPython("sys.stdout.flush(); sys.stderr.flush()");
      self.postMessage({ type: "ready", more });
    } catch (error) {
      self.postMessage({ type: "stopped", text: String(error) });
    }
  };
  self.postMessage({ type: "ready", more: false });
}

async function isolated(packages) {
  const py = await loadRuntime();
  const runtime = py.pyimport("browser_workers");
  runtime.initialize(packages);
  return runtime.invoke;
}

if (self.location.search === "?isolated") {
  // Register before loading WASM so the first message cannot be lost.
  let ready;
  self.onmessage = async ({ data: { packages, spec, name, payload } }) => {
    try {
      ready ??= isolated(packages);
      const invoke = await ready;
      const [ok, data] = await invoke(spec, name, payload);
      self.postMessage({ ok, data });
    } catch (error) {
      self.postMessage({ error: String(error) });
    }
  };
} else {
  start().catch((error) => {
    self.postMessage({ type: "stopped", text: String(error) });
  });
}
