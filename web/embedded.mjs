// Start with an installed wheel and a blank document. No REPL assets.
import assert from "node:assert/strict";
import { basename } from "node:path";
import { chromium } from "playwright-core";

const browser = await chromium.launch();
async function check(runtime) {
  const page = await browser.newPage();
  const base = new URL("build/embedded/", process.argv[2]);
  const wheel = new URL(basename(process.argv[3]), base).href;
  await page.goto(base.href);
  const indexURL = new URL(`../../node_modules/${runtime}/`, base).href;
  await page.addScriptTag({ url: indexURL + "pyodide.js" });
  await page.addScriptTag({ url: "./browser_workers.js" });
  const result = await page.evaluate(async ({ wheel, indexURL }) => {
    const py = await loadPyodide({ indexURL });
    await py.loadPackage(wheel);
    const run = py.runPython(`
from importlib.util import find_spec
from ocotillo import Session
assert find_spec("browser_workers") is None and find_spec("browser_console") is None
session = Session()
session.run("(import (scheme base) (ocotillo workers) (ocotillo futures))")
def run(source):
    session.run(source)
    return session.env.get("answer")
run`);
    let missing = "";
    try {
      await run.callPromising("(make-worker-pool 1)");
    } catch (error) {
      missing = error.message;
    }
    const sizes = [];
    let closed = 0;
    const secondChild = Promise.withResolvers();
    const config = { wheel, indexURL, template: "4242" };
    OcotilloWorkers.registerWorkerFactory(py, (size) => {
      sizes.push(size);
      const child = new Worker("../../embedded-worker.js", { type: "module" });
      if (size === 2 && sizes.length === 3) secondChild.resolve();
      const terminate = child.terminate.bind(child);
      child.terminate = () => { closed++; terminate(); };
      return child;
    }, () => config);
    const output = [];
    py.setStdout({ batched: line => output.push(line) });
    await run.callPromising(`
(import (scheme base) (scheme write) (ocotillo workers) (ocotillo futures))
(display (call-with-worker-pool (make-worker-pool 1)
  (lambda (pool)
    (await (worker-submit! pool '(scheme base) '* '(6 7))))))
(newline)`);
    py.runPython("import sys; sys.stdout.flush()");
    await run.callPromising("(define pool (make-worker-pool 2))");
    config.template = "changed";
    // A second registration affects only future pools. Exercise a loader
    // failure on that host without touching the first pool's snapshot.
    OcotilloWorkers.registerWorkerFactory(py, () => new Worker("../../embedded-worker.js", { type: "module" }), () => ({}));
    let failed = "";
    try {
      await run.callPromising(`
(call-with-worker-pool (make-worker-pool 1)
  (lambda (p) (await (worker-submit! p '(scheme base) '+ '()))))`);
    } catch (error) {
      failed = error.message;
    }
    await run.callPromising(`
(define (job name . args) (worker-submit! pool '(embedded fixture) name args))
(define (check x) (unless x (error "embedded worker check failed")))
(check (= 4242 (await (job 'template))))
(check (= 25 (await (job 'set-day! 25))))
(check (guard (e (else #t)) (await (job 'absent)) #f))
(check (= 25 (await (job 'day))))
(define a (job 'finish))
(define b (job 'finish))`);
    // Wait for both slots to dispatch before closing admission.
    await secondChild.promise;
    const checks = await run.callPromising(`
(worker-shutdown! pool)
(check (not (worker-terminated? pool)))
(check (equal? '(25 10) (await-all (list a b))))
(check (worker-await-termination! pool 20))
(set! answer (worker-terminated? pool))`);
    run.destroy();
    return { missing, failed, output, version: py.version, checks, sizes, closed, local: py.FS.analyzePath("/app/template").exists };
  }, { wheel, indexURL });
  assert.match(result.missing, /no browser worker host registered.*registerWorkerFactory/);
  assert.match(result.failed, /Missing application wheel/);
  assert.deepEqual(result.output, ["42"]);
  assert.equal(result.checks, true);
  assert.deepEqual(result.sizes, [1, 2, 2]);
  assert.equal(result.closed, 3);
  assert.equal(result.local, false);
  console.log(`Pyodide ${result.version} printed 42 and passed embedded worker checks.`);
  await page.close();
}

try {
  await check("pyodide-314");
  await check("pyodide");
} finally {
  await browser.close();
}
