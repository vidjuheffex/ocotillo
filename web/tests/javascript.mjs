// The emitted ES modules are loaded by a real browser without the REPL,
// Pyodide, or any other runtime asset.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../../", import.meta.url));
const output = mkdtempSync(join(tmpdir(), "ocotillo-js-"));
let browser;
try {
    const modules = new Map();
    for (const [name, exports] of [
        ["arith", ["count-down", "constant"]],
        ["control", ["loop", "save", "resume", "catch"]],
        ["ffi", []],
        ["counter", []],
        ["conversions", []],
        ["identifier-syntax", []],
        ["stateful", []],
        ["ports", []],
        ["rationalize", []],
        ["standard", []],
        ["ffi-dom", ["click-count", "disconnect"]],
        ["future-dom", ["wait-for-result", "manual-rejected?", "load-json"]],
    ]) {
        const file = join(output, name + ".mjs");
        execFileSync("uv", ["run", "--locked", "ocotillo", "build",
            "--target", "javascript", "tests/javascript/" + name + ".scm",
            "-o", file, ...exports.flatMap(value => ["--export", value])], { cwd: root });
        modules.set("/" + name + ".mjs", readFileSync(file, "utf8"));
    }
    modules.set("/ffi-host.mjs", readFileSync(join(root, "tests/javascript/ffi-host.mjs"), "utf8"));
    browser = await chromium.launch({
        ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
        args: ["--no-sandbox"],
    });
    const page = await browser.newPage();
    const unexpected = [];
    await page.route("**/*", async route => {
        const url = new URL(route.request().url());
        if (url.origin === "http://ocotillo.test" && url.pathname === "/") {
            await route.fulfill({ contentType: "text/html", body: '<!doctype html><title>JavaScript target</title><link rel="icon" href="data:,">' });
        } else if (url.origin === "http://ocotillo.test" && url.pathname === "/future-data") {
            await route.fulfill({ contentType: "text/plain", body: "native fetch" });
        } else if (url.origin === "http://ocotillo.test" && url.pathname === "/future-redirect") {
            await route.fulfill({ status: 302, headers: { location: "/future-data" }, body: "" });
        } else if (url.origin === "http://ocotillo.test" && url.pathname === "/future-json") {
            await route.fulfill({ contentType: "application/json", body: '{"answer":42}' });
        } else if (url.origin === "http://ocotillo.test" && modules.has(url.pathname)) {
            await route.fulfill({ contentType: "text/javascript", body: modules.get(url.pathname) });
        } else {
            unexpected.push(url.href);
            await route.abort();
        }
    });
    await page.goto("http://ocotillo.test/");
    await page.evaluate(async () => {
        const button = document.createElement("button");
        button.id = "counter";
        document.body.appendChild(button);
        await import("/counter.mjs");
    });
    const counter = page.locator("#counter");
    for (const expected of ["1", "2"]) {
        await counter.click();
        assert.equal(await counter.textContent(), expected);
    }
    const state = await page.evaluate(async () => (await import("/stateful.mjs")).default);
    assert.equal(state, 42n);
    const place = await page.evaluate(async () => (await import("/identifier-syntax.mjs")).default);
    assert.equal(place, 42n);
    console.log("SRFI 211 identifier-syntax passed in Chromium");
    const text = await page.evaluate(async () => String((await import("/ports.mjs")).default));
    assert.equal(text, "🌵 Ocotillo");
    console.log("Scheme string and bytevector ports passed in Chromium");
    const standard = await page.evaluate(async () => String((await import("/standard.mjs")).default));
    assert.equal(standard, '{"n":9007199254740993,"n":"Straße"}');
    console.log("Unicode, math, time, cxr and SRFI 180 passed in Chromium");
    const approximation = await page.evaluate(async () => String((await import("/rationalize.mjs")).default));
    assert.equal(approximation, "1/3 domain");
    console.log("Scheme rationalize and condition predicates passed in Chromium");
    const label = await page.evaluate(async () => String((await import("/conversions.mjs")).default));
    assert.equal(label, "Count: 9007199254740993");
    console.log("Scheme counter and shared number conversions passed in Chromium");
    const result = await page.evaluate(async () => {
        const direct = await import("/arith.mjs");
        const cps = await import("/control.mjs");
        const ffi = await import("/ffi.mjs");
        const dom = await import("/ffi-dom.mjs");
        const button = document.getElementById("scheme-button");
        button.click();
        button.click();
        dom.disconnect();
        button.click();
        const futures = await import("/future-dom.mjs");
        const futureButton = document.getElementById("future-button");
        futureButton.click();
        const pending = futureButton.textContent;
        const fetched = await futures["wait-for-result"]();
        // The listener and exported waiter both resume on the native event loop.
        const saved = cps.save();
        let boundary;
        try { cps.resume(); } catch (error) { boundary = error.message; }
        return [
            direct.default, direct["count-down"](150000n), direct.constant,
            cps.default, cps.loop(150000n), saved, boundary, cps.catch(), cps.loop(1n),
            ffi.default, button.textContent, dom["click-count"](),
            pending, fetched, futureButton.textContent,
            await futures["manual-rejected?"](), await futures["load-json"](),
        ].map(String);
    });
    assert.deepEqual(result, ["42", "42", "42", "42", "42", "0",
        "continuation crossed JavaScript invocation", "42", "42", "42", "clicked", "2",
        "pending", "native fetch", "native fetch", "true", "42"]);
    assert.deepEqual(unexpected, []);
    console.log("Standalone JavaScript modules passed in Chromium");
} finally {
    await browser?.close();
    rmSync(output, { recursive: true, force: true });
}
