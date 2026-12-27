import assert from "node:assert/strict";

/** Check social metadata and follow the REPL link through the published manual. */
export async function checkSite(browser, page) {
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
}
