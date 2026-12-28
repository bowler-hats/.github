// Headless check of the approval page's list mode (garde/approve opened without a fragment) against a stubbed
// api.github.com: the waiting pull requests only, titles as text (no markup from the API), the rate limit message, the
// Sign link and the signing step it opens, and the Copy button after a signature (Chromium's virtual authenticator).
// Run by test_approval_page.py when Playwright is installed. Usage: node approve_list_e2e.js <page dir> <out.json>
const { chromium } = require("playwright");
const http = require("http"), fs = require("fs"), path = require("path"), assert = require("assert");
const ROOT = path.resolve(process.argv[2]), OUT = process.argv[3];
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" };
const SHA1 = "1".repeat(40), SHA2 = "2".repeat(40), SHA3 = "3".repeat(40), SHA4 = "4".repeat(40);
const EVIL = "<img src=x onerror=alert(1)>";

const server = http.createServer((req, res) => {
  const name = req.url.split("?")[0] === "/" ? "index.html" : req.url.split("?")[0].slice(1);
  const file = path.join(ROOT, path.basename(name));
  if (!fs.existsSync(file)) { res.writeHead(404); return res.end(); }
  // the CSP of _headers, as the host serves it
  res.writeHead(200, { "Content-Type": types[path.extname(file)] || "text/plain",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src https://api.github.com; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" });
  res.end(fs.readFileSync(file));
});

function api(mode, calls) {
  return async (route) => {
    const url = new URL(route.request().url());
    calls.push(url.pathname + url.search);
    const json = (status, body, headers = {}) => route.fulfill({ status, contentType: "application/json",
      headers: Object.assign({ "access-control-allow-origin": "*",
        "access-control-expose-headers": "x-ratelimit-remaining, x-ratelimit-reset" }, headers),
      body: JSON.stringify(body) });
    if (mode === "limit") return json(403, { message: "API rate limit exceeded" },
      { "x-ratelimit-remaining": "0", "x-ratelimit-reset": String(Math.floor(Date.now() / 1000) + 1800) });
    if (url.pathname === "/search/issues") {
      assert.match(url.searchParams.get("q"), /^org:bowler-hats is:pr is:open$/);
      return json(200, { total_count: 4, items: [
        { number: 33, repository_url: "https://api.github.com/repos/bowler-hats/.github" },
        { number: 4, repository_url: "https://api.github.com/repos/bowler-hats/demo" },
        { number: 9, repository_url: "https://api.github.com/repos/bowler-hats/demo" },
        { number: 12, repository_url: "https://api.github.com/repos/bowler-hats/demo" },
        { number: 1, repository_url: "https://api.github.com/repos/someone-else/x" } ] });
    }
    if (url.pathname === "/repos/bowler-hats/.github/pulls")
      return json(200, [{ number: 33, title: EVIL, head: { sha: SHA1 }, base: { repo: { id: 1483780929 } } }]);
    if (url.pathname === "/repos/bowler-hats/demo/pulls")
      return json(200, [{ number: 4, title: "Waiting too", head: { sha: SHA2 }, base: { repo: { id: 55 } } },
                        { number: 9, title: "Judged draft", head: { sha: SHA3 }, base: { repo: { id: 55 } } },
                        { number: 12, title: "Judged, objected", head: { sha: SHA4 }, base: { repo: { id: 55 } } }]);
    const m = /^\/repos\/bowler-hats\/[^/]+\/commits\/([0-9a-f]{40})\/check-runs$/.exec(url.pathname);
    if (m) {
      assert.equal(url.searchParams.get("check_name"), null);
      const run = (id, sha, conclusion, at, name = "verrou", app = "github-actions") => ({ id, name, head_sha: sha,
        status: "completed", conclusion, started_at: at, app: { slug: app } });
      const runs = { [SHA1]: [run(1, SHA1, "success", "2026-12-18T01:00:00Z"), run(2, SHA1, "failure", "2026-12-19T01:00:00Z"),
                              run(9, SHA1, "success", "2026-12-19T01:00:00Z", "juge")],
                     [SHA2]: [run(3, SHA2, "failure", "2026-12-19T01:00:00Z")],
                     [SHA3]: [run(4, SHA3, "success", "2026-12-19T01:00:00Z"), run(5, SHA3, "failure", "2026-12-19T01:00:00Z", "juge"),
                              run(10, SHA3, "failure", "2026-12-20T01:00:00Z", "verrou", "another-app")],
                     [SHA4]: [run(6, SHA4, "success", "2026-12-19T01:00:00Z"), run(7, SHA4, "failure", "2026-12-19T01:00:00Z", "juge"),
                              run(8, SHA4, "success", "2026-12-18T01:00:00Z", "juge")] };
      return json(200, { total_count: 1, check_runs: runs[m[1]] || [] });
    }
    const notes = { 5: "judged draft: not asked yet; rerun this job once it is ready",
                    7: "judged pull request: the judge objects; it needs the owner's approval of its head commit" };
    const n = /^\/repos\/bowler-hats\/demo\/check-runs\/(\d+)\/annotations$/.exec(url.pathname);
    if (n && notes[n[1]]) return json(200, [{ title: "garde juge", message: notes[n[1]], annotation_level: "failure" }]);
    if (url.pathname.startsWith("/repos/bowler-hats/.github/pulls/33"))
      return json(200, { title: EVIL, head: { sha: SHA1 } });
    return json(404, { message: "Not Found" });
  };
}

(async () => {
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://localhost:${server.address().port}/`;
  const browser = await chromium.launch();
  let failures = 0;
  const check = async (name, fn) => {
    try { await fn(); console.log("ok   " + name); } catch (e) { failures++; console.log("FAIL " + name + ": " + e.message); }
  };
  const open = async (mode, hash = "") => {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const calls = [], dialogs = [], errors = [];
    page.on("dialog", (d) => { dialogs.push(d.message()); d.dismiss(); });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("https://api.github.com/**", api(mode, calls));
    await page.goto(base + hash);
    return { ctx, page, calls, dialogs, errors };
  };

  await check("list shows the waiting pull requests only, titles as text", async () => {
    const { ctx, page, calls, dialogs, errors } = await open("ok");
    await page.waitForFunction(() => /wait for your signature at/.test(document.getElementById("status").textContent));
    const items = await page.$$eval("#items li", (l) => l.map((x) => x.innerText));
    assert.equal(items.length, 3, JSON.stringify(items));
    assert.ok(items[0].includes("bowler-hats/.github #33") && items[0].includes(EVIL), items[0]);
    assert.ok(items[1].includes("bowler-hats/demo #4") && items[1].includes(SHA2.slice(0, 12)));
    assert.ok(items[2].includes("bowler-hats/demo #12") && items[2].includes(SHA4.slice(0, 12)), "judged, objected (GH-100)");
    assert.equal(await page.$$eval("#items img", (x) => x.length), 0, "no element made from a title");
    assert.equal(dialogs.length, 0); assert.deepEqual(errors, []);
    assert.ok(calls.length <= 9, "few calls: " + calls.length);
    assert.ok(await page.isVisible("text=public repositories only"));
    await ctx.close();
  });

  await check("Sign leads to the signing flow with the right fragment", async () => {
    const { ctx, page, dialogs } = await open("ok");
    await page.waitForSelector("#items li a");
    const href = await page.$eval("#items li a", (a) => a.getAttribute("href"));
    assert.equal(href, `#v=1&repo=bowler-hats%2F.github&rid=1483780929&pr=33&sha=${SHA1}`);
    await page.click("#items li a");
    await page.waitForSelector("#sign:not([hidden])");
    assert.equal(await page.textContent("#repo"), "bowler-hats/.github");
    assert.equal(await page.textContent("#pr"), "33");
    assert.equal(await page.textContent("#sha"), SHA1);
    assert.ok(await page.isHidden("#list"));
    await page.waitForFunction(() => document.getElementById("title").textContent.length > 0);
    assert.equal(await page.textContent("#title"), "“" + EVIL + "”");
    assert.equal(await page.$$eval("img", (x) => x.length), 0);
    assert.equal(dialogs.length, 0);
    await ctx.close();
  });

  await check("rate limit gives a clear message", async () => {
    const { ctx, page } = await open("limit");
    await page.waitForSelector("#error:not([hidden])");
    const t = await page.textContent("#error");
    assert.match(t, /limit of anonymous requests is reached/);
    assert.match(t, /resets at/);
    assert.equal(await page.$$eval("#items li", (x) => x.length), 0);
    await ctx.close();
  });

  await check("existing fragment flow unchanged; invalid link refused", async () => {
    const { ctx, page } = await open("ok", `#v=1&repo=bowler-hats/demo&rid=55&pr=4&sha=${SHA2}`);
    await page.waitForSelector("#sign:not([hidden])");
    assert.equal(await page.textContent("#pr"), "4");
    assert.equal(await page.textContent("#sha"), SHA2);
    assert.ok(await page.isHidden("#list"));
    await page.goto(base + "#v=1&repo=bowler-hats/demo&rid=55&pr=4&sha=xyz");
    await page.reload();                                  // a fragment change alone does not reload, as before
    await page.waitForSelector("#error:not([hidden])");
    assert.match(await page.textContent("#error"), /not a valid approval link/);
    await ctx.close();
  });

  await check("after signing, Copy copies the exact full line", async () => {
    const ctx = await browser.newContext({ permissions: ["clipboard-read", "clipboard-write"] });
    const page = await ctx.newPage();
    await page.route("https://api.github.com/**", api("ok", []));
    // A virtual authenticator: create a passkey on this origin, then sign with it.
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("WebAuthn.enable");
    await cdp.send("WebAuthn.addVirtualAuthenticator", { options: { protocol: "ctap2", transport: "internal",
      hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } });
    await page.goto(base + "#register");
    await page.click("#create");
    await page.waitForSelector("#out:not([hidden])");
    const entry = await page.inputValue("#result");
    await page.goto(base + "about-blank-not-there");     // leave, then come back on the signing link
    await page.goto(base + `#v=1&repo=bowler-hats/.github&rid=1483780929&pr=33&sha=${SHA1}`);
    await page.waitForSelector("#sign:not([hidden])");
    await page.click("#go");
    await page.waitForFunction(() => document.getElementById("result").value.startsWith("Owner-approval: "));
    const line = await page.inputValue("#result");
    assert.match(line, new RegExp(`^Owner-approval: ${SHA1} gA1\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+$`));
    assert.ok(await page.isVisible("#result"), "the textarea stays visible as the fallback");
    const why = await page.evaluate(() => navigator.clipboard.writeText("probe").then(() => "ok", (e) => e.name + ": " + e.message));
    assert.equal(why, "ok", "the clipboard of the test browser");
    await page.click("#copy");
    await page.waitForFunction(() => document.getElementById("copy").textContent === "Copied", null, { timeout: 5000 });
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), line);
    fs.writeFileSync(OUT, JSON.stringify({ entry: JSON.parse(entry), line }));
    await ctx.close();
  });

  await browser.close();
  server.close();
  console.log(failures ? `${failures} failure(s)` : "all passed");
  process.exit(failures ? 1 : 0);
})();
