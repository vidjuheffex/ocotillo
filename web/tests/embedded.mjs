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
from pathlib import Path
from tempfile import TemporaryDirectory
from ocotillo import Session, load
assert find_spec("browser_workers") is None and find_spec("browser_console") is None
with TemporaryDirectory() as root:
    lib = Path(root) / "title.sld"
    source = '(define-library (title) (export title) (import (scheme base)) (begin (define title "A")))'
    lib.write_text(source)
    panel = load(source="(import (title))", library_path=[root])
    assert panel["title"] == "A" and panel.dependencies() == (lib.resolve(),)
    lib.write_text(source.replace('"A"', '"B"'))
    assert panel.reload() and panel["title"] == "B"
    panel.eval("(import (scheme base) (ocotillo reload)) (define (current-title) title)")
    saved = panel["current-title"]
    panel["edited"] = source.replace('"A"', '"C"')
    panel.eval("(reload-library-from-string! '(title) edited)")
    assert saved() == "C" and lib.read_text() == source.replace('"A"', '"B"')
session = Session()
session.eval("(import (scheme base) (ocotillo workers) (ocotillo futures))")
def run(source):
    session.eval(source)
    return session["answer"]
run`);
    // A suspended task must not replace its caller's thread or output port.
    const isolated = await run.callPromising(`
(import (only (srfi 18) current-thread thread-sleep!) (scheme write) (srfi 158))
(define answer
  (let* ((caller (current-thread))
         (ready? #f)
         (resume? #f)
         (task (spawn (lambda ()
                        (parameterize ((current-output-port (open-output-string)))
                          (set! ready? #t)
                          (let wait () (unless resume? (thread-sleep! 0.001) (wait)))
                          (display "child")
                          (get-output-string (current-output-port)))))))
    (let wait () (unless ready? (thread-sleep! 0.001) (wait)))
    (let ((same? (eq? caller (current-thread)))
          (port (current-output-port)))
      (set! resume? #t)
      (and (equal? (await task) "child") same?
           (eq? port (current-output-port))
           (equal? (generator->list
                     (make-coroutine-generator (lambda (yield) (yield 1) (yield 2))))
                   '(1 2))))))`);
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
      const child = new Worker("../../tests/embedded-worker.js", { type: "module" });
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
    OcotilloWorkers.registerWorkerFactory(py, () => new Worker("../../tests/embedded-worker.js", { type: "module" }), () => ({}));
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
    // Observe actual invocation replies before the adapter receives them.
    async function exercise(mode) {
      let attempts = 0, terminated = 0, replies = 0, snapshots = 0;
      const exits = [];
      OcotilloWorkers.registerWorkerFactory(py, () => {
        attempts++;
        if (mode === "construct") throw new Error("Construction failed");
        const fail = mode === "always" || (mode === "once" && attempts === 1);
        const child = new Worker("../../tests/embedded-worker.js" + (fail ? "?fail" : ""), { type: "module" });
        const terminate = child.terminate.bind(child);
        const exit = Promise.withResolvers();
        exits.push(exit.promise);
        child.terminate = () => { terminated++; terminate(); exit.resolve(); };
        child.addEventListener("message", event => {
          if (typeof event.data[0] !== "boolean") return;
          replies++;
          if (mode === "lost") {
            event.stopImmediatePropagation();
            child.dispatchEvent(new MessageEvent("messageerror"));
          }
        });
        return child;
      }, () => { snapshots++; return config; }, { startupRetries: 1 });
      const args = mode === "raise" ? "'error '(\"export failed\")" : "'* '(6 7)";
      let outcome;
      try {
        outcome = await run.callPromising(`
(set! answer (call-with-worker-pool (make-worker-pool 1)
  (lambda (p) (await (worker-submit! p '(scheme base) ${args})))))`);
      } catch (error) {
        outcome = error.message;
      }
      // The dispatcher can finish closing idle children on the next turn.
      await Promise.all(exits);
      return { attempts, terminated, replies, snapshots, outcome };
    }
    const retries = {};
    for (const mode of ["once", "always", "construct", "raise", "lost"]) {
      retries[mode] = await exercise(mode);
    }
    run.destroy();
    return { isolated, retries, missing, failed, output, version: py.version, checks, sizes, closed, local: py.FS.analyzePath("/app/template").exists };
  }, { wheel, indexURL });
  assert.equal(result.isolated, true);
  const { once, always, construct, raise, lost } = result.retries;
  assert.equal(once.outcome, 42);
  assert.match(always.outcome, /2 attempts.*Template unavailable/);
  assert.match(construct.outcome, /2 attempts.*Construction failed/);
  assert.match(raise.outcome, /export failed/);
  assert.match(lost.outcome, /Invalid worker reply/);
  function checkCounts({ attempts, terminated, replies, snapshots }, expected) {
    assert.equal(snapshots, 1);
    assert.deepEqual([attempts, terminated, replies], expected);
  }
  checkCounts(once, [2, 2, 1]);
  checkCounts(always, [2, 2, 0]);
  checkCounts(construct, [2, 0, 0]);
  checkCounts(raise, [1, 1, 1]);
  checkCounts(lost, [1, 1, 1]);
  assert.match(result.missing, /no browser worker host registered.*registerWorkerFactory/);
  assert.match(result.failed, /1 attempt: .*Missing application wheel/);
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
