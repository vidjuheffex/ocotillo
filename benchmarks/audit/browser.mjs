/** Measure a local Pyodide source install in fresh Chromium pages. */
import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { chromium } from "../../web/node_modules/playwright-core/index.mjs";

const archive = execFileSync("git", ["archive", "--format=zip", process.argv[2] ?? "HEAD", "ocotillo"],
                             { maxBuffer: 32 * 1024 * 1024 });
const source = readFileSync("benchmarks/workloads/mandelbrot.scm", "utf8");
const browser = await chromium.launch();
const results = [];
try {
  for (const runtime of ["pyodide", "pyodide-314"]) {
    const dir = "web/node_modules/" + runtime + "/";
    for (let i = 0; i < 4; i++) {
      const page = await browser.newPage();
      await page.route("**/*", route => {
        const name = new URL(route.request().url()).pathname.slice(1);
        if (!name) return route.fulfill({ contentType: "text/html", body: "<html></html>" });
        if (name === "source.zip") return route.fulfill({ body: archive });
        if (!readdirSync(dir).includes(name)) return route.abort();
        return route.fulfill({ path: dir + name });
      });
      await page.goto("http://localhost/");
      await page.addScriptTag({ url: "/pyodide.js" });
      const data = await page.evaluate(async ({source, i}) => {
        const start = performance.now();
        const py = await loadPyodide({ indexURL: "http://localhost/" });
        const engine = performance.now() - start;
        py.unpackArchive(await (await fetch("/source.zip")).arrayBuffer(), "zip", {extractDir: "/scheme"});
        py.globals.set("source", source);
        py.globals.set("first", i % 2 === 0);
        const report = py.runPython(`
import sys, json, time
sys.path.insert(0, "/scheme")
start = time.perf_counter()
from ocotillo import Session
session = Session()
report = {"first_session": (time.perf_counter() - start) * 1000}
for flag in (first, not first):
    if hasattr(session._compiler, "_evaluate_direct"):
        session = Session(import_base=False)
        if not flag:
            session._compiler.evaluate_source = session._compiler._evaluate_direct
        session.eval("(import (scheme base))")
    else:
        session = Session(persistent=flag)
    samples = []
    for _ in range(11):
        start = time.perf_counter()
        session.eval(source)
        compiled = time.perf_counter()
        value = session["run"]()
        end = time.perf_counter()
        assert value == 41771
        samples.append([(compiled-start)*1000, (end-compiled)*1000])
    report["default" if flag else "escape"] = [sorted(t)[4] for t in zip(*samples[2:])]
json.dumps(report)`);
        return { version: py.version, engine, ...JSON.parse(report) };
      }, {source, i});
      results.push(data);
      await page.close();
    }
  }
  console.log(JSON.stringify(results, null, 2));
} finally {
  await browser.close();
}
