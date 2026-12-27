import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";
import { demos } from "./demos.js";

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  page.context().setDefaultTimeout(60_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(process.argv[2]);
  // Social crawlers read the static HTML; the image must also be deployed.
  const siteURL = "https://vidjuheffex.github.io/ocotillo/";
  const tagline = "An R7RS Scheme for the Python ecosystem.";
  const imageURL = new URL("social-card.png", siteURL).href;
  assert.equal(await page.locator('link[rel="canonical"]').getAttribute("href"), siteURL);
  for (const [selector, expected] of [
    ['meta[name="description"]', tagline],
    ['meta[property="og:type"]', "website"],
    ['meta[property="og:title"]', "Ocotillo"],
    ['meta[property="og:description"]', tagline],
    ['meta[property="og:url"]', siteURL],
    ['meta[property="og:image"]', imageURL],
    ['meta[property="og:image:width"]', "1200"],
    ['meta[property="og:image:height"]', "630"],
    ['meta[property="og:image:type"]', "image/png"],
    ['meta[property="og:image:alt"]', "Ocotillo logo and the text: An R7RS Scheme for the Python ecosystem."],
    ['meta[name="twitter:card"]', "summary_large_image"],
    ['meta[name="twitter:title"]', "Ocotillo"],
    ['meta[name="twitter:description"]', tagline],
    ['meta[name="twitter:image"]', imageURL],
    ['meta[name="twitter:image:alt"]', "Ocotillo logo and the text: An R7RS Scheme for the Python ecosystem."],
  ]) {
    assert.equal(await page.locator(selector).getAttribute("content"), expected, selector);
  }
  assert.deepEqual(await page.evaluate(async () => {
    const image = new Image();
    image.src = new URL("social-card.png", location.href).href;
    await image.decode();
    return [image.naturalWidth, image.naturalHeight];
  }), [1200, 630]);
  // The manual is static and works under a GitHub Pages project subpath.
  const docs = await browser.newPage();
  const docsLink = await page.getByRole("link", { name: "Docs", exact: true }).getAttribute("href");
  assert.equal(docsLink, "./docs/");
  const docsURL = new URL(docsLink, page.url());
  assert.ok((await docs.goto(docsURL.href)).ok());
  await docs.evaluate(() => document.fonts.ready.then(() => {}));
  assert.equal(await docs.locator("body").evaluate(el => getComputedStyle(el).color), "rgb(29, 48, 42)");
  assert.ok(await docs.evaluate(() =>
    [...document.fonts].some(font => font.family.includes("Lexend Deca") && font.status === "loaded")
  ));
  const nav = docs.locator(".manual-sidebar");
  await nav.getByRole("link", { name: "Standards & Compatibility", exact: true }).click();
  assert.ok(docs.url().endsWith("/compatibility/"));
  await docs.getByRole("heading", { name: "Standards & Compatibility", level: 1 }).waitFor();
  await docs.locator(".manual-content").getByRole("cell", { name: "Tangerine libraries", exact: true }).waitFor();
  await nav.getByRole("link", { name: "Fetch, Futures & Executors", exact: true }).click();
  assert.ok(docs.url().endsWith("/fetch-futures/"));
  await docs.getByRole("heading", { name: "Futures", exact: true }).waitFor();
  await docs.getByRole("heading", { name: "Executors", exact: true }).waitFor();
  await nav.getByRole("link", { name: "Home", exact: true }).click();
  await docs.getByRole("link", { name: "Browse API Reference" }).click();
  const index = docs.locator(".manual-content");
  const generators = "SRFI 158 - Generators and Accumulators";
  for (const [number, docket] of [[1, "RED"], [8, "YELLOW"], [158, "TANGERINE"]]) {
    const badge = index.locator(`a[href="srfi${number}/"] + .docket`);
    assert.equal(await badge.innerText(), docket);
  }
  await index.getByRole("link", { name: "SRFI 290 - Futures", exact: true }).waitFor();
  assert.equal(await index.locator('a[href="srfi290/"] + .docket').count(), 0);
  await index.getByRole("link", { name: generators, exact: true }).click();
  await docs.getByRole("heading", { name: generators, level: 1, exact: true }).waitFor();
  assert.equal(await docs.title(), `${generators} · Ocotillo`);
  assert.equal(await nav.locator('[aria-current="page"]').innerText(), generators);
  assert.equal(await nav.locator('[aria-current="page"] + .docket').innerText(), "TANGERINE");
  assert.equal(await docs.locator(".manual-content > .docket").innerText(), "TANGERINE");
  await docs.getByRole("heading", { name: "make-range-generator", exact: true }).waitFor();
  assert.equal(await docs.getByRole("link", { name: "Official specification" }).getAttribute("href"), "https://srfi.schemers.org/srfi-158/");
  await docs.getByRole("heading", { name: "Implementation notes", exact: true }).waitFor();
  assert.match(await docs.locator(".manual-content").textContent(), /WebAssembly stack/);
  assert.ok(docs.url().endsWith("/reference/srfi158/"));
  assert.ok((await docs.request.get(new URL("search/search_index.json", docsURL).href)).ok());
  await docs.getByRole("searchbox", { name: "Search documentation" }).fill("make-range-generator");
  const searchResponse = docs.waitForResponse(response => response.request().isNavigationRequest() && response.url().includes("/search/?q="));
  await docs.getByRole("button", { name: "Search", exact: true }).click();
  assert.ok((await searchResponse).ok());
  await docs.locator("#mkdocs-search-results a").filter({ hasText: "make-range-generator" }).first().waitFor();
  await docs.close();
  // Role locators skip hidden panels, so these follow whichever tab is selected.
  const input = page.getByRole("textbox", { name: "Scheme input" });
  const transcript = page.getByRole("log");
  const runButton = page.getByRole("button", { name: "Run", exact: true });

  /** Fail immediately with the worker's traceback if startup or evaluation stops. */
  async function waitForStatus(expected) {
    const state = page.getByRole("status");
    await state.filter({ hasText: new RegExp(`^(${expected}|Stopped)$`) }).waitFor();
    assert.equal(await state.textContent(), expected, await transcript.textContent());
  }

  async function enter(source, expected = "Ready") {
    await input.fill(source);
    await input.press("Enter");
    await waitForStatus(expected);
  }

  await waitForStatus("Ready");
  assert.equal(await input.inputValue(), "");
  const release = (await readFile(new URL("../ocotillo/__init__.py", import.meta.url), "utf8"))
    .match(/^__version__ = "(.+)"$/m)[1];
  const banner = `Ocotillo ${release}\n`;
  assert.equal(await transcript.textContent(), banner);
  await page.evaluate(() => document.fonts.ready.then(() => {}));
  assert.ok(await page.evaluate(() =>
    [...document.fonts].some((font) => font.family.includes("Lexend Deca") && font.status === "loaded")
  ));

  const manifest = JSON.parse(await readFile(new URL("./package.json", import.meta.url)));
  await enter(`(import (only platform python_version) (only pyodide __version__))
(list (python_version) __version__)`);
  const versions = (await transcript.textContent()).match(/\n\("([^"]+)" "([^"]+)"\)\n$/);
  assert.ok(versions, await transcript.textContent());
  assert.match(versions[1], /^3\.12\./);
  assert.equal(versions[2], manifest.dependencies.pyodide);
  console.log(`Browser Python ${versions[1]}, Pyodide ${versions[2]}`);

  // A library is loaded as the build compiled it, and isn't compiled here.
  await enter(`(import (only builtins getattr __import__))
(getattr (__import__ "srfi1") "__file__")`);
  assert.match(await transcript.textContent(), /\n"\/scheme\/srfi1\.py"\n$/);

  // Native numeric fast paths must preserve Scheme exactness and signed zero
  // on the browser's Python runtime as well.
  await enter(`(import (scheme base) (scheme inexact))
(and (eqv? (/ 7.5 3.0) 2.5)
     (eqv? (/ 5 2.0) 2.5)
     (eqv? (/ 7 3) 7/3)
     (eqv? (/ 3.0 -0.0) -inf.0)
     (nan? (/ 0.0 0.0))
     (eqv? (exact (floor -3.5)) -4)
     (eqv? (exact 3.125) 25/8))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  await enter(`(import (ocotillo classes) (ocotillo python))
(define-interface located (location ()))
(define-class (position x) (<root>)
  (implements located)
  (ivars (public x x))
  (methods (coordinate () x) (location () (coordinate self))))
(define-class (marker n) (position n)
  (init (position-x-set! self (+ 1 (position-x self))))
  (methods (coordinate () (+ 1 (super)))))
(define mark (make-marker 41))
(and (position? mark) (= (position-x mark) 42) (= (location mark) 43)
     (eq? (object-class mark) marker) (not (procedure? marker)))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  await enter(`(let ((task (make-dict "due_date" None)))
  (and (none? (task.get "due_date" #f))
       (eq? None (task.get "missing"))
       (eq? None (or None "default"))
       (not (none? #f))))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  await enter(`(import (only collections UserList))
(define-class (doubled-list) (UserList)
  (methods (insert (index value) (super index (* 2 value)))))
(define doubled (make-doubled-list))
(.insert doubled 0 21)
(and (is-a? doubled UserList) (= (item-ref doubled 0) 42))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  await enter(`(define (decorate-position base)
  (define-class (decorated n) (base n)
    (methods (coordinate () (+ 1 (super)))))
  (location (make-decorated 41)))
(= (decorate-position position) 42)`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // Fetch must use the same URL profile in the browser build, too.
  await enter('(import (scheme base) (ocotillo fetch) (prefix (srfi 291) draft:))\n(request-url (draft:make-request "HTTPS://FAß.example:443/a/../caf%C3%A9/%FF%GG?#fragment"))');
  assert.match(await transcript.textContent(), /\n"https:\/\/xn--fa-hia\.example\/caf%C3%A9\/%FF%GG\?#fragment"\n$/);
  const fetchURL = new URL("index.html", page.url()).href;
  await enter('(let ((r (fetch ' + JSON.stringify(fetchURL) + '))) (and (response-ok? r) (> (string-length (response-text r)) 0)))');
  assert.match(await transcript.textContent(), /\n#t\n$/);
  const exactFetchURL = fetchURL + "?raw=%2f%GG";
  const exactRequest = page.waitForRequest(request => request.url().startsWith(fetchURL + "?raw="));
  await enter('(let ((r (fetch ' + JSON.stringify(exactFetchURL) + '))) (and (response-ok? r) (> (string-length (response-text r)) 0)))');
  assert.match(await transcript.textContent(), /\n#t\n$/);
  assert.equal((await exactRequest).url(), exactFetchURL);
  console.log("Browser Fetch URL profile and same-origin requests passed.");

  const releaseChain = `class Node:
    __slots__ = ("next",)

    def __init__(self):
        self.next = None

root = cur = Node()
for _ in range(9999):
    cur.next = Node()
    cur = cur.next
del root
del cur
print("Chain released")
`;
  await enter(`(import (only builtins exec dict))
(exec ${JSON.stringify(releaseChain)} (dict))`);
  assert.match(await transcript.textContent(), /\nChain released\n$/);

  await enter(`(import (scheme base) (scheme lazy))
(define (count-from n)
  (cons n (delay (count-from (+ n 1)))))
(define (take-stream n stream)
  (let loop ((n n) (stream stream) (acc '()))
    (if (zero? n)
        (reverse acc)
        (loop (- n 1) (force (cdr stream)) (cons (car stream) acc)))))
(define (skip-stream n stream)
  (if (zero? n)
      (car stream)
      (skip-stream (- n 1) (force (cdr stream)))))`);
  for (const length of [5000, 100000]) {
    await enter(`(length (take-stream ${length} (count-from 10)))`);
    assert.ok((await transcript.textContent()).endsWith(`\n${length}\n`));
  }
  await enter("(define root (count-from 10))\n(skip-stream 100000 root)");
  assert.match(await transcript.textContent(), /\n100010\n$/);
  await enter("(set! root #f)");
  await enter("(+ 20 22)");
  assert.match(await transcript.textContent(), /\n42\n$/);
  assert.equal(await transcript.locator(".error").count(), 0);
  console.log("Lazy-stream traversal and release passed.");

  for (const [title, setupResult, nextResult] of [
    ["Scheme packages with Akku", "42", "(3 2)"],
    ["Python packages with micropip", '"1,234,567"', '"987,654,321"'],
    ["Pattern macros", "(1 4 9 16 25)", "(11 12 13)"],
    ["Lazy streams", "(1 2 3 4 5)", "(10 11 12 13 14 15 16 17)"],
  ]) {
    // Hold the package download so a fast response can't hide the setup state
    // between checking its label and checking the disabled Run button.
    const download = Promise.withResolvers();
    if (title === "Python packages with micropip") {
      await page.context().route("**/micropip-*.whl", async (route) => {
        await download.promise;
        await route.continue();
      }, { times: 1 });
    }
    // A demo opens as a tab on this page instead of in another window.
    const windows = page.context().pages().length;
    await page.getByRole("link", { name: new RegExp(title) }).click();
    await page.getByRole("tab", { name: title, selected: true }).waitFor();
    assert.equal(page.context().pages().length, windows);
    const loading = page.locator(".session:not([hidden]) .status.demo-loading");
    if (title === "Python packages with micropip") {
      try {
        // With the install still running, the demo hasn't reached its next step.
        await transcript.filter({ hasText: "Installing humanize…" }).waitFor();
        assert.equal(await loading.textContent(), "Running demo…");
        assert.ok(await runButton.isDisabled());
        assert.equal(await input.inputValue(), "");
        assert.equal(await transcript.locator(".command").count(), 1);
      } finally {
        download.resolve();
      }
    }
    await waitForStatus("Ready");
    assert.equal(await loading.count(), 0);
    assert.ok((await transcript.textContent()).endsWith(setupResult + "\n"), await transcript.textContent());
    // Each step was entered at its own prompt, ahead of the output it produced.
    const { steps } = [...demos.values()].find((demo) => demo.title === title);
    assert.deepEqual(await transcript.locator(".command").allTextContents(), steps.map((step) => `scm> ${step}\n`));
    if (title === "Scheme packages with Akku") {
      assert.match(await transcript.textContent(), /\(rapid receive\)\)\nInstalling \(rapid receive\)…\nscm> ;; Then import it\./);
    }
    await runButton.click();
    await waitForStatus("Ready");
    assert.ok((await transcript.textContent()).endsWith(nextResult + "\n"), await transcript.textContent());
    if (title === "Python packages with micropip") {
      await enter('(install-python-package "invalid ???")\n(+ 8000 765)');
      assert.match((await transcript.locator(".error").allTextContents()).join(""), /Could not install invalid/);
      assert.doesNotMatch(await transcript.textContent(), /\n8765\n/);
      await enter("(intcomma 1000)");
      assert.ok((await transcript.textContent()).endsWith('"1,000"\n'));
    }
    if (title === "Scheme packages with Akku") {
      await page.getByRole("button", { name: "Restart" }).click();
      await waitForStatus("Ready");
      assert.ok((await transcript.textContent()).endsWith(setupResult + "\n"));
      await runButton.click();
      await waitForStatus("Ready");
      assert.ok((await transcript.textContent()).endsWith(nextResult + "\n"));
    }
    await page.getByRole("button", { name: `Close ${title}` }).click();
    await page.getByRole("tab", { name: "Console", selected: true }).waitFor();
    assert.equal(await page.getByRole("tab").count(), 1);
  }

  await enter('(if (member "(rapid receive)" (available-scheme-packages)) #t #f)');
  assert.match(await transcript.textContent(), /\n#t\n$/);
  await enter("(scheme-package-libraries '(rapid receive))");
  assert.match(await transcript.textContent(), /\(\(rapid receive\)\)\n$/);
  await enter("(cond-expand ((library (rapid receive)) #t) (else #f))");
  assert.match(await transcript.textContent(), /\n#f\n$/);
  await enter("(install-scheme-package '(missing package))\n(+ 43200 1)");
  assert.match(await transcript.textContent(), /outside the tested catalog/);
  assert.doesNotMatch(await transcript.textContent(), /\n43201\n/);
  const registry = await (await page.request.get(new URL("akku/catalog.json", process.argv[2]).href)).json();
  const releaseUrl = new URL(`akku/${registry["(rapid receive)"].sha256}.tgz`, process.argv[2]).href;
  await page.context().route(releaseUrl, route => route.fulfill({ body: "corrupted" }), { times: 1 });
  await enter("(install-scheme-package '(rapid receive))");
  assert.match(await transcript.textContent(), /checksum/);
  await enter('(install-scheme-package "(rapid receive)")\n(import (rapid receive))\n(receive (a b) (values 40 2) (+ a b))');
  assert.match(await transcript.textContent(), /\n42\n$/);
  await page.context().route(releaseUrl, route => route.abort());
  await enter("(install-scheme-package '(rapid receive))\n(+ 30 7)");
  assert.match(await transcript.textContent(), /\n37\n$/);
  // A demo stops at a failed step instead of entering the ones that depend on it.
  await page.getByRole("link", { name: /Scheme packages/ }).click();
  await waitForStatus("Ready");
  assert.match((await transcript.locator(".error").allTextContents()).join(""), /Could not install \(rapid receive\)/);
  assert.equal(await transcript.locator(".command").count(), 1);
  await page.getByRole("button", { name: /^Close Scheme packages/ }).click();
  const queueUrl = new URL(`akku/${registry["(pfds queue)"].sha256}.tgz`, process.argv[2]).href;
  await page.context().route(queueUrl, route => route.abort(), { times: 1 });
  await enter("(install-scheme-package '(pfds queue))");
  await enter("(cond-expand ((library (pfds lazy-list)) #t) (else #f))");
  assert.match(await transcript.textContent(), /\n#f\n$/);
  await enter("(install-scheme-package '(pfds queue))\n(import (pfds queue))\n(queue->list (list->queue '(3 1 4)))");
  assert.match(await transcript.textContent(), /\(3 1 4\)\n$/);

  await enter("(define (double n)", "Continue input");
  await enter("  (+ n n))");
  await enter("(import (srfi 1) (scheme write))\n(map double (iota 4))");
  assert.match(await transcript.textContent(), /\(0 2 4 6\)\n$/);
  await enter('(display "hé🙂")');
  assert.match(await transcript.textContent(), /\nhé🙂/);
  await enter('(error "try again")');
  const stderr = await transcript.locator(".error").allTextContents();
  assert.match(stderr.join(""), /try again/);
  await enter("(double 21)");
  assert.match(await transcript.textContent(), /\n42\n$/);

  await enter(`(import (srfi 27) (srfi 151) (srfi 160 s16) (srfi 170) (srfi 192))
(let ((port (open-input-bytevector #u8(42 43))))
  (set-port-position! port 1)
  (list (random-integer 1) (bit-count -1) (s16vector->list #s16(-5 7))
        (file-info-directory? (file-info "/tmp" #t)) (read-u8 port)))`);
  assert.match(await transcript.textContent(), /\(0 0 \(-5 7\) #t 43\)\n$/);

  const xmlURL = new URL("example.xml", page.url()).href;
  await page.context().route(xmlURL, route => route.fulfill({
    contentType: "application/xml", body: "<root>loaded</root>",
  }), { times: 1 });
  await enter(`(import (ocotillo xml) (only (sxml xpath-context--xlink) sxml:document))
(let ((url ${JSON.stringify(xmlURL)}))
  (parameterize ((current-xml-resource-loader
                  (lambda (kind uri)
                    (and (eq? kind 'document) (equal? uri url) (fetch-xml-resource uri)))))
    (equal? '(*TOP* (root "loaded")) (sxml:document url))))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  await enter(String.raw`(import (ocotillo scribble))
(documentation->html (scribble->sxml "\\bold{offline}"))`);
  assert.ok((await transcript.textContent()).endsWith('"<strong>offline</strong>"\n'));

  // Pass parser-created nodes through the bundled Scheme libraries in Pyodide.
  await enter(`(import (ssax parsing) (htmlprag) (sxml ddo-txpath)
               (sxml modif) (sxml serializer))
(let* ((doc (ssax:xml->sxml (open-input-string "<r><i id='x'>A</i></r>") '()))
       (edit (sxml:modify '("//i[@id]" rename b)))
       (result ((ddo:xpath-expr "//b | /r/b") (edit doc))))
  (list (srl:sxml->html-noindent (car result))
        (length ((ddo:txpath "//a[@href]") (html->sxml "<a href='u'>Go</a>")))))`);
  assert.ok((await transcript.textContent()).endsWith('("<b id=\\"x\\">A</b>" 1)\n'));

  await enter(`(import (scheme lazy) (sxml lazy-xpath) (sxml guides) (sxml stx-engine))
(let* ((tree (list '*TOP* (list 'p "A") (delay '(p "B"))))
       (nodes (lazy:result->list ((lazy:txpath "/p") tree)))
       (rules (sxml:stylesheet
                (list 'p (lambda (node templates root env) (cons 'b (cdr node)))))))
  (list (sxml-guide-flat nodes) (stx:apply-templates nodes rules tree #f)))`);
  assert.ok((await transcript.textContent()).endsWith('(((p)) ((b "A") (b "B")))\n'));

  // Packed numeric vectors must retain their Scheme types when pickled in
  // the browser worker, including the complex interleaved representation.
  await enter(`(import (prefix (only pickle dumps loads) pv:)
        (prefix (scheme vector f64) pv64:)
        (prefix (srfi 160 c128) pvc:))
(let* ((original (pv64:vector->f64vector #(10.0 20.0)))
       (restored (pv:loads (pv:dumps original)))
       (z (pv:loads (pv:dumps (pvc:c128vector 1.0+2.0i)))))
  (and (pv64:f64vector? restored)
       (= (pv64:f64vector-ref restored 1) 20.0)
       (pvc:c128vector? z)
       (= (pvc:c128vector-ref z 0) 1.0+2.0i)
       (begin
         (pv64:f64vector-set! restored 1 30.0)
         (and (= (pv64:f64vector-ref restored 1) 30.0)
              (= (pv64:f64vector-ref original 1) 20.0)))))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // Native bulk operations run on the same packed arrays in Pyodide.
  await enter(`(let ((v (pv64:f64vector 1.0 2.0 3.0 4.0))
       (z (pvc:c128vector 1.0+2.0i 3.0+4.0i 5.0+6.0i)))
  (pv64:f64vector-fill! v 9.0 1 3)
  (pv64:f64vector-reverse-copy! v 1 v 0 3)
  (pvc:c128vector-reverse! z)
  (and (equal? (pv64:f64vector->list v) '(1.0 9.0 9.0 1.0))
       (equal? (pvc:c128vector->list z) '(5.0+6.0i 3.0+4.0i 1.0+2.0i))
       (= (pvc:c128vector-length (pvc:c128vector-append z z)) 6)))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // Guarded compiler scalar paths, including dynamic indices and writes.
  await enter(`(let ((v (pv64:f64vector 1.0 2.0 3.0)))
  (let loop ((i 0) (sum 0.0))
    (if (= i (pv64:f64vector-length v))
        (and (= sum 6.0) (= (pv64:f64vector-ref v 2) 6.0))
        (let ((x (pv64:f64vector-ref v i)))
          (pv64:f64vector-set! v i 6.0)
          (loop (+ i 1) (+ sum x))))))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // Calculated scalar operands use the guarded paths within procedures.
  // Exercise a nested packed read inside a computed setter as well as
  // capturing an index before its binding is changed by the value operand.
  await enter(`(let ((v (pv64:f64vector 1.0 2.0 3.0)))
  (define (update v base i)
    (pv64:f64vector-set! v (+ base i) (* 2.0 (pv64:f64vector-ref v (+ base i))))
    (pv64:f64vector-ref v (+ base i)))
  (define (capture v i)
    (vector-set! v i (begin (set! i 1) #f))
    v)
  (and (= (update v 1 0) 4.0)
       (equal? (pv64:f64vector->list v) '(1.0 4.0 3.0))
       (equal? (capture (vector 1 2) 0) #(#f 2))))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // The guarded range loop handles exact integer bounds and keeps the
  // original comparison for inexact bounds (including on Pyodide).
  await enter(`(let ((v (pv64:f64vector 1.0 2.0 3.0)))
  (define (sum-through n)
    (do ((i 0 (+ i 1)) (total 0.0 (+ total (pv64:f64vector-ref v i))))
        ((= i n) total)))
  (and (= (sum-through 3) 6.0) (= (sum-through 3.0) 6.0)
       (= (sum-through 0) 0.0)))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // The compiler can prove affine indices and float element expressions
  // without dropping the runtime receiver, callable or upper-bound checks.
  await enter(`(let ((v (pv64:f64vector 0.0 0.0 0.0 0.0)))
  (define (ramp n)
    (do ((i 0 (+ i 1))) ((= i n) v)
      (pv64:f64vector-set! v (+ (* i 2) 1) (+ i 0.5))))
  (equal? (pv64:f64vector->list (ramp 2)) '(0.0 0.5 0.0 1.5)))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);

  // The browser's Python has no threads. The procedure of a coroutine
  // generator has a WebAssembly stack of its own here instead.
  await enter(`(import (srfi 158))
(list (generator->list (gmap + (make-range-generator 0 3) (generator 10 20 30)))
      (generator->list (make-coroutine-generator (lambda (yield) (yield 1) (yield 2))))
      (generator->list (make-for-each-generator vector-for-each #(a b))))`);
  assert.match(await transcript.textContent(), /\(\(10 21 32\) \(1 2\) \(a b\)\)\n$/);

  // Syntax parameters and identifier macros are the compiler's, so they work
  // here. A coroutine generator of SRFI 190 is one of SRFI 158's.
  await enter(`(import (srfi 139) (srfi 190) (srfi 211 identifier-syntax))
(define-syntax-parameter it (identifier-syntax 'default))
(list it
      (syntax-parameterize ((it (identifier-syntax 'adjusted))) it)
      (generator->list (coroutine-generator (yield 1) (yield 2))))`);
  assert.match(await transcript.textContent(), /\(default adjusted \(1 2\)\)\n$/);

  // A body sees the parameter bindings and the handlers of each call, and
  // keeps its own from one value to the next.
  await enter(`(define setting (make-parameter 'default))
(define g
  (make-coroutine-generator
    (lambda (yield)
      (yield (setting))
      (parameterize ((setting 'of-the-body))
        (yield (setting))
        (guard (e (#t (yield (list 'caught e (setting)))))
          (yield (setting))
          (raise 'in-the-body)))
      (yield (setting))
      (raise 'out-of-the-body))))
(let* ((a (g))
       (b (parameterize ((setting 'of-the-call)) (g)))
       (c (g))
       (d (g))
       (e (parameterize ((setting 'of-the-call)) (g)))
       (f (guard (e (#t (list 'reached-the-call e))) (g))))
  (list a b c d e f (setting) (eof-object? (g))))`);
  assert.match(
    await transcript.textContent(),
    /\(default of-the-body of-the-body \(caught in-the-body of-the-body\) of-the-call \(reached-the-call out-of-the-body\) default #t\)\n$/,
  );

  // A callback must not inherit the finished body's mark or bindings.
  await enter(`(import (only (ocotillo python) dot-syntax) (only asyncio get_event_loop))
(define seen '())
(define (reader) (make-coroutine-generator (lambda (yield) (yield (setting)))))
(define finished (reader))
(define (look!) (set! seen (list (setting) (eof-object? (finished)))))
(parameterize ((setting 'of-a-call-that-returned)) (generator->list finished))
(.call_soon (get_event_loop) look!)
(list (generator->list (reader)) seen)`);
  assert.match(await transcript.textContent(), /\(\(default\) \(default #t\)\)\n$/);

  // A generator that is let go while its procedure is suspended is unwound
  // at the event loop's next turn, in no call's dynamic environment.
  await enter(`(define log '())
(define (note! item) (set! log (cons item log)))
(define (start-and-drop!)
  (let ((g (make-coroutine-generator
             (lambda (yield)
               (dynamic-wind
                 (lambda () (note! 'in))
                 (lambda () (yield 1) (yield 2))
                 (lambda () (note! (list 'out (setting)))))))))
    (parameterize ((setting 'of-the-call)) (g))))
(start-and-drop!)
(import (only gc collect))
(collect)
log`);
  assert.match(await transcript.textContent(), /\n\(in\)\n$/);
  for (let tries = 0; ; tries++) {
    await enter("log");
    if (/\n\(\(out default\) in\)\n$/.test(await transcript.textContent())) break;
    assert.ok(tries < 20, await transcript.textContent());
  }

  // The suites that the tests run on a Python with threads, without what
  // needs a thread there.
  for (const suite of ["test_srfi158.scm", "test_srfi190.scm"]) {
    await enter(await readFile(new URL(`../tests/${suite}`, import.meta.url), "utf8"));
    assert.match(
      await transcript.textContent(),
      /%%%% Summary: [1-9]\d* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed\n(#[tf]\n)?$/,
      suite,
    );
  }
  assert.equal(await transcript.locator(".error").count(), stderr.length);
  console.log("Coroutine generator suites passed.");

  // Exercise the actual portable Tangerine algorithms in WASM, not
  // just import availability or documentation generation. Prefix the
  // incompatible state macros so both editions coexist in one session.
  await enter(String.raw`(import (prefix (scheme regex) rx:)
        (prefix (scheme flonum) fl:)
        (prefix (scheme show) old:)
        (prefix (srfi 166) new:))
(and (rx:regexp-matches? '(*? "a") "aaa")
     (equal? (rx:regexp-extract 'grapheme "🇺🇸a") '("🇺🇸" "a"))
     (rx:regexp-matches? '(w/nocase (: "a" (look-ahead "B") "b")) "ab")
      (rx:regexp-matches? '(: ($ (+ alpha)) "-" (backref 1)) "abc-abc")
      (rx:regexp-matches? '(: "ab" (look-behind "ab") "c") "abc")
     (not fl:fl-fast-fl+*)
     (not (cond-expand (fl-fast-fl+* #t) (else #f)))
     (= (fl:fl+* 2.0 3.0 4.0) 10.0)
     (= (fl:flquotient 0.5 0.1) 4.0)
     (< (abs (- (fl:flfirst-bessel 0 1.0) 0.7651976865579666)) 1e-12)
     (equal? (old:show #f (old:with ((width 3)) (old:wrapped/char "ab" "cd")))
             "abc\nd\n")
     (equal? (new:show #f (new:with ((new:width 3)) (new:wrapped/char "ab" "cd")))
             "abc\nd")
     (equal? (new:show #f (new:columnar 1 'infinite (new:line-numbers)
                           " " (new:displayed "a\nb\n"))) "1 a\n2 b\n")
     (equal? (new:show #f (new:trimmed/lazy 5 (new:joined/range new:displayed 0)))
             "01234")
     (equal? (new:show #f "a" (new:fn ((n new:col)) n)) "a1"))`);
  assert.match(await transcript.textContent(), /\n#t\n$/);
  console.log("Tangerine regex, flonum and both formatting interfaces passed in WASM.");

  await enter(`(import (only time perf_counter))
(let* ((count 20000)
       (start (perf_counter))
       (total (generator-fold + 0
                (make-coroutine-generator
                  (lambda (yield)
                    (let loop ((i 0))
                      (when (< i count) (yield i) (loop (+ i 1))))))))
       (elapsed (- (perf_counter) start)))
  (list total (exact (round (* 1e6 (/ elapsed count))))))`);
  const cost = (await transcript.textContent()).match(/\n\(199990000 (\d+)\)\n$/);
  assert.ok(cost, await transcript.textContent());
  console.log(`A value of a coroutine generator took ${cost[1]} µs.`);

  // Run each desktop suite in the console. Some files print several
  // independent SRFI 64 summaries, all of which must succeed.
  for (const suite of ["test_srfi18.scm", "test_futures.scm", "test_executors.scm", "browser/workers.scm"]) {
    const source = await readFile(new URL(`../tests/${suite}`, import.meta.url), "utf8");
    const before = (await transcript.textContent()).length;
    await enter(source);
    const output = (await transcript.textContent()).slice(before);
    const summaries = output.match(/^%%%% Summary: .*$/gm) ?? [];
    assert.ok(summaries.length, output.slice(-1500));
    for (const summary of summaries) {
      assert.match(summary, /^%%%% Summary: [1-9]\d* passed, 0 failed, 0 skipped, 0 expected failed, 0 unexpected passed$/, output.slice(-1500));
    }
    assert.equal(await transcript.locator(".error").count(), stderr.length, output.slice(-1500));
    console.log(`Browser ${suite} passed.`);
  }

  // The parent installed these libraries earlier. A fresh Web Worker
  // must be able to use them even after the download route is blocked.
  await page.context().route(queueUrl, route => route.abort());
  await enter(`(call-with-worker-pool (make-worker-pool 2)
  (lambda (pool)
    (let* ((a (worker-submit! pool '(pfds queue) 'queue? '(1)))
           (b (worker-submit! pool '(scheme base) '* '(6 7))))
      (await-all (list a b)))))`);
  assert.match(await transcript.textContent(), /\n\(#f 42\)\n$/);
  await page.context().unroute(queueUrl);
  console.log("Browser worker package snapshot passed.");

  // Hold each response until both requests arrive. Serial, blocking Fetch
  // would deadlock here even if both requests eventually returned 200.
  const concurrentURL = fetchURL + "?concurrent=";
  const both = Promise.withResolvers();
  const requests = new Set();
  const pattern = (url) => url.href.startsWith(concurrentURL);
  await page.context().route(pattern, async (route) => {
    const url = route.request().url();
    requests.add(url);
    if (requests.size === 2) both.resolve();
    await both.promise;
    await route.fulfill({ contentType: "text/plain", body: url.slice(-1) });
  });
  try {
    await enter(`(import (ocotillo fetch) (ocotillo futures))
(await-all (list (async (response-text (fetch ${JSON.stringify(concurrentURL + "a")})))
                 (async (response-text (fetch ${JSON.stringify(concurrentURL + "b")})))))`);
    assert.equal(requests.size, 2);
    assert.match(await transcript.textContent(), /\n\("a" "b"\)\n$/);
  } finally {
    both.resolve();
    await page.context().unroute(pattern);
  }
  console.log("Concurrent browser Fetch passed.");

  // Restart must also work while Scheme owns the worker's event loop.
  await input.fill("(let loop () (loop))");
  await input.press("Enter");
  await waitForStatus("Running…");
  await page.getByRole("button", { name: "Restart" }).click();
  await waitForStatus("Ready");
  await enter("(+ 20 22)");
  assert.match(await transcript.textContent(), /\n42\n$/);
  await enter("(cond-expand ((library (rapid receive)) #t) (else #f))");
  assert.match(await transcript.textContent(), /\n#f\n$/);

  // Another session gets its own interpreter and leaves this one's transcript alone.
  await enter("(define here 41)");
  const first = await transcript.textContent();
  await page.getByRole("button", { name: "New session" }).click();
  const second = page.getByRole("tab", { name: "Console 2" });
  await second.and(page.getByRole("tab", { selected: true })).waitFor();
  await waitForStatus("Ready");
  assert.equal(await transcript.textContent(), banner);
  await enter("here");
  assert.match((await transcript.locator(".error").allTextContents()).join(""), /unbound identifier: here/);
  await second.press("ArrowLeft");
  await page.getByRole("tab", { name: "Console", exact: true, selected: true }).waitFor();
  assert.equal(await transcript.textContent(), first);
  await enter("(+ here 1)");
  assert.match(await transcript.textContent(), /\n42\n$/);
  await page.getByRole("button", { name: "Close Console 2" }).click();
  assert.equal(await page.getByRole("tab").count(), 1);
  assert.equal(await page.getByRole("button", { name: /^Close/ }).count(), 0);
  // Simulate a host without JSPI before Pyodide feature detection.
  await page.context().route("**/worker.js", async (route) => {
    const response = await route.fetch();
    const disable = "delete WebAssembly.Suspending; delete WebAssembly.promising;\n";
    await route.fulfill({ response, body: disable + await response.text() });
  });
  await page.getByRole("button", { name: "Restart" }).click();
  await waitForStatus("Ready");
  await enter(`(import (scheme base) (ocotillo futures))
(guard (e (else 'unavailable)) (await (async 42)))
(+ 40 2)`);
  assert.match(await transcript.textContent(), /\nunavailable\n42\n$/);
  assert.deepEqual(errors, []);
  console.log("Browser REPL passed.");
} finally {
  await browser.close();
}
