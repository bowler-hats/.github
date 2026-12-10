// End-to-end check of the approval page (garde/approve) with Chromium's virtual authenticator (CTAP2, internal, UV),
// served on localhost; run by test_approval_page.py when Playwright is installed. Usage: node approve_e2e.js <page dir> <out.json>
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');
const dir = path.resolve(process.argv[2]), out = process.argv[3];
const server = http.createServer((req, res) => {
  // Only files of the page's folder: a path that resolves outside it is refused (no `..` out of the folder).
  const asked = req.url.split(/[?#]/)[0];
  const f = path.resolve(dir, '.' + (asked === '/' ? '/index.html' : asked));
  if (!f.startsWith(dir + path.sep)) { res.writeHead(404); res.end(); return; }
  const type = f.endsWith('.js') ? 'text/javascript' : f.endsWith('.css') ? 'text/css' : 'text/html';
  fs.readFile(f, (e, d) => { if (e) { res.writeHead(404); res.end(); } else { res.writeHead(200, {'Content-Type': type}); res.end(d); } });
}).listen(0, 'localhost', async () => {
  const port = server.address().port, base = `http://localhost:${port}/`;
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const errors = [];
  await page.route('https://api.github.com/**', r => r.fulfill({ status: 404, body: '{}' }));   // offline: a private repository
  page.on('console', m => { if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) errors.push(m.text()); });
  page.on('pageerror', e => errors.push(String(e)));
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('WebAuthn.enable');
  await cdp.send('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal',
    hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } });
  await page.goto(base + '#register');
  await page.click('#create');
  await page.waitForSelector('#out:not([hidden])', { timeout: 10000 });
  const entry = await page.inputValue('#result');
  const fingerprint = await page.textContent('#fingerprint');
  const sha = 'a'.repeat(40);
  await page.goto(base + 'index.html#v=1&repo=Example/Example&rid=42&pr=12&sha=' + sha);
  await page.reload();
  const shown = await page.textContent('#pr'), commit = await page.getAttribute('#commit', 'href');
  await page.goto(base + 'index.html#v=1&repo=Example/Example&rid=042&pr=12&sha=' + sha);
  await page.reload();
  const leading = await page.textContent('#error');
  await page.goto(base + 'index.html#v=1&repo=Example/Example&rid=42&pr=12&sha=' + sha);
  await page.reload();
  await page.click('#go');
  await page.waitForSelector('#out:not([hidden])', { timeout: 10000 });
  const line = await page.inputValue('#result');
  fs.writeFileSync(out, JSON.stringify({ entry: JSON.parse(entry), fingerprint, line, shown, commit, leading, errors }, null, 1));
  await browser.close(); server.close();
});
