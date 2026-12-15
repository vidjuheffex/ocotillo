// Test application. Its only responsibilities are loading its own interpreter,
// installing the wheel and mounting its own code and data.
importScripts("./node_modules/pyodide/pyodide.js", "./build/embedded/browser_workers.js");

OcotilloWorkers.serveWorker(async ({ wheel, template }) => {
  if (!wheel) throw new Error("Missing application wheel");
  const py = await loadPyodide({ indexURL: new URL("./node_modules/pyodide/", location.href).href });
  await py.loadPackage(wheel);
  const code = await fetch("./build/embedded/embedded_fixture.py");
  if (!code.ok) throw new Error("Missing compiled fixture");
  py.FS.mkdir("/app");
  py.FS.writeFile("/app/embedded_fixture.py", new Uint8Array(await code.arrayBuffer()));
  py.FS.writeFile("/app/template", template);
  py.runPython("from ocotillo import libraries; libraries.configure(prebuilt='/app')");
  return py;
});
