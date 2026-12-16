import { loadPyodide } from "./pyodide/pyodide.mjs";
import "./browser_workers.js";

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
  const host = py.pyimport("browser_console");
  OcotilloWorkers.registerWorkerFactory(py,
    () => new Worker(new URL("?isolated", self.location.href), { type: "module" }),
    () => host.package_snapshot());
  py.setStdout(stream("stdout"));
  py.setStderr(stream("stderr"));
  const push = host.start_console();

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

if (self.location.search === "?isolated") {
  OcotilloWorkers.serveWorker(async (packages) => {
    const py = await loadRuntime();
    py.pyimport("browser_console").mount_snapshot(packages);
    return py;
  });
} else {
  start().catch((error) => {
    self.postMessage({ type: "stopped", text: String(error) });
  });
}
