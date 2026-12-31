// Before/after of a pull request that changes what is displayed: renders the same screens of the base and of the
// branch merged with it, compares them element by element (elements.mjs), then by picture (page.py), and writes one
// self-contained page. No model involved.
//   node compare.mjs <repository> <base> <head> <settings.mjs> <output folder>
//   node compare.mjs --touched <repository> <base> <head> <settings.mjs>   prints yes or no
// Settings and guarantees: README.md. Exit code: 0 everything compared, 1 something could not be compared or needs a
// look (never reported as "nothing changed"). CHROME names the browser; without it, the installed Google Chrome.
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { changes, digest, properties, read } from './elements.mjs';

const args = process.argv.slice(2);
const touchedOnly = args[0] === '--touched' && Boolean(args.shift());
const [repo, base, head, settingsFile, out] = args;
const started = Date.now();
const git = (...a) => execFileSync('git', ['-C', repo, '-c', 'core.quotePath=false', ...a],
  { encoding: 'utf8', maxBuffer: 1 << 28, stdio: ['ignore', 'pipe', 'pipe'] }).trim();
const settings = (await import(pathToFileURL(path.resolve(settingsFile)).href)).default;
const changedFiles = () => git('diff', '--name-only', '--no-renames', `${base}...${head}`, '--', ...settings.paths).split('\n').filter(Boolean);

// First characters of a text, never half of one: an emoji cut in two cannot be written.
const short = (text, length) => [...text.toWellFormed()].slice(0, length).join('');

if (touchedOnly) {
  console.log(changedFiles().length ? 'yes' : 'no');
  process.exit(0);
}

const TITLE = settings.title;
const WAIT = settings.wait ?? 900;
const TILE = 6000; // Chromium paints white beyond 16,000 pixels of one picture
const MAX_HEIGHT = settings.maxHeight ?? 250000;
const MAX_LINKS = settings.limit ?? 40;
const MAX_FOUND = 8; // undeclared screens that change, shown
const MAX_NEAR = 3; // changes out of view (in a list, a window), brought into view for one screen
const LIMIT = started + 60000 * (Number(process.env.BEFORE_AFTER_MINUTES) || 12); // then the page is made of what is done
const PROFILES = [
  { name: 'desktop', width: 1400, height: 900, scheme: 'light', scale: 1 },
  { name: 'phone', width: 390, height: 844, scheme: 'light', scale: 2 },
  { name: 'dark', width: 1400, height: 900, scheme: 'dark', scale: 1 },
];

const work = fs.mkdtempSync(path.join(os.tmpdir(), 'before-after-'));
const servers = {};
const running = []; // stops of every server started, one that never answered included
fs.rmSync(out, { recursive: true, force: true });
fs.mkdirSync(out, { recursive: true });
const cleanUp = () => {
  running.forEach((stop) => stop());
  fs.rmSync(work, { recursive: true, force: true });
};
const giveUp = (reason) => {
  const line = `${TITLE} : NON COMPARÉ : ${reason}\n`;
  fs.writeFileSync(path.join(out, 'summary.txt'), line);
  // A page all the same: its link is what the person looks for, and no link reads as "nothing changed".
  const text = line.replace(/[&<]/g, (c) => (c === '&' ? '&amp;' : '&lt;'));
  fs.writeFileSync(path.join(out, 'page.html'), '<!DOCTYPE html><html lang="fr"><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Avant après : non comparé</title>'
    + `<style>:root{color-scheme:light dark}body{font:18px/1.5 system-ui,sans-serif;margin:24px;overflow-wrap:anywhere}</style><p>${text}</p></html>`);
  process.stdout.write(line);
  cleanUp();
  process.exit(1);
};
process.on('uncaughtException', (e) => giveUp(e.message));
process.on('unhandledRejection', (e) => giveUp(e?.message ?? String(e)));
process.on('SIGTERM', () => giveUp('délai dépassé'));
const twice = settings.views.map((v) => v.name).find((name, i, all) => all.indexOf(name) !== i);
if (twice) giveUp(`deux écrans portent le nom « ${twice} » dans le réglage`);

// --- Both states, extracted, prepared and served -------------------------------------------------------------------

const TYPES = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript',
  '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.png': 'image/png', '.webp': 'image/webp',
  '.jpg': 'image/jpeg', '.avif': 'image/avif',
};
const serveFolder = (root) => new Promise((resolve) => {
  const server = http.createServer((request, answer) => {
    try {
      const asked = path.join(root, decodeURIComponent(request.url.split('?')[0]));
      if (!asked.startsWith(path.resolve(root) + path.sep)) throw new Error('outside');
      const file = fs.statSync(asked).isDirectory() ? path.join(asked, 'index.html') : asked;
      const content = fs.readFileSync(file);
      answer.writeHead(200, { 'content-type': TYPES[path.extname(file)] || 'application/octet-stream' });
      answer.end(content);
    } catch {
      answer.writeHead(404);
      answer.end('not found');
    }
  });
  running.push(() => server.close());
  server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${server.address().port}/`));
});
// The command prints the address it listens on (http://127.0.0.1:<port>) and is stopped with its whole process group.
const serveCommand = (command, cwd) => new Promise((resolve, reject) => {
  const child = spawn('bash', ['-c', command], { cwd, detached: true });
  running.push(() => { try { process.kill(-child.pid); } catch { /* already gone */ } });
  let text = '';
  const read = (data) => {
    text += data;
    const address = text.match(/https?:\/\/127\.0\.0\.1:\d+/);
    if (address) resolve(`${address[0]}/`);
  };
  child.stdout.on('data', read);
  child.stderr.on('data', read);
  child.on('exit', (code) => reject(new Error(`serveur arrêté (${code}) : ${text.slice(-300)}`)));
  setTimeout(() => reject(new Error('serveur muet après 40 s')), 40000).unref();
});
const prepare = (command, cwd, side) => new Promise((resolve, reject) => {
  const child = spawn('bash', ['-c', command], { cwd });
  let text = '';
  child.stdout.on('data', (d) => { text += d; });
  child.stderr.on('data', (d) => { text += d; });
  child.on('exit', (code) => (code ? reject(new Error(`préparation « ${side} » : ${text.slice(-400)}`)) : resolve()));
});

for (const ref of [base, head]) git('rev-parse', '--verify', '--quiet', `${ref}^{commit}`);
let merged;
try {
  merged = git('merge-tree', '--write-tree', base, head).split('\n')[0];
} catch (e) {
  giveUp(e.status === 1 ? 'la branche est en conflit avec sa base' : `git n'a pas pu fusionner : ${short(String(e.stderr), 200)}`);
}
const touched = changedFiles();
await Promise.all([['before', base], ['after', merged]].map(async ([side, ref]) => {
  const folder = path.join(work, side);
  fs.mkdirSync(folder);
  // Not `git archive`, which leaves out what the repository keeps from its releases (`export-ignore`).
  const env = { ...process.env, GIT_INDEX_FILE: path.join(work, `${side}.index`) };
  execFileSync('git', ['-C', repo, 'read-tree', ref], { env });
  execFileSync('git', ['-C', repo, 'checkout-index', '--all', '--quiet', `--prefix=${folder}/`], { env });
  if (settings.prepare) await prepare(settings.prepare, folder, side === 'before' ? 'avant' : 'après');
  servers[side] = settings.serve ? await serveCommand(settings.serve, folder) : await serveFolder(path.join(folder, settings.root || '.'));
}));
// The second capture of the base comes from a server started later, so that what follows the server's clock moves too.
servers.again = settings.serve ? await serveCommand(settings.serve, path.join(work, 'before')).catch(() => null) : servers.before;
const oneServer = !servers.again;
servers.again ??= servers.before;

// --- One screen, opened and settled --------------------------------------------------------------------------------

const { chromium } = await import('playwright-core');
const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: 'chrome' });
const short1 = (e) => short(e.message.split('\n')[0], 200);
const workers = Math.min(8, Math.max(2, Math.ceil(os.availableParallelism() / 2)));
const inParallel = (jobs, task) => {
  const left = [...jobs];
  return Promise.all([...Array(workers)].map(async () => { while (left.length) await task(left.shift()); }));
};
const inTime = (work1) => Promise.race([work1, new Promise((resolve, reject) => {
  setTimeout(() => reject(new Error('temps dépassé')), Math.max(0, LIMIT - Date.now())).unref();
})]);

// Same time, no network outside this machine, what the settings ask before the page loads.
const open = async (side, url, profile, opened) => {
  const phone = profile.name === 'phone';
  const context = await browser.newContext({
    viewport: { width: profile.width, height: profile.height }, deviceScaleFactor: profile.scale, isMobile: phone, hasTouch: phone,
    colorScheme: profile.scheme, reducedMotion: 'reduce', locale: 'fr-FR', timezoneId: 'Europe/Paris',
  });
  opened.push(context);
  const page = await context.newPage();
  const it = { side, page, errors: [], bodies: new Map(), fonts: {}, waiting: [] };
  page.on('pageerror', (e) => it.errors.push(`script : ${short(e.message, 160)}`));
  page.on('response', (answer) => {
    const type = answer.request().resourceType();
    if (!/image|font/.test(type)) return;
    it.waiting.push(answer.body().then((body) => {
      it.bodies.set(answer.url(), digest(body));
      if (type === 'font') it.fonts[digest(body)] = answer.url().split('/').pop();
    }, () => {}));
  });
  await page.route((address) => address.hostname !== '127.0.0.1', (route) => route.abort());
  await page.routeWebSocket((address) => address.hostname !== '127.0.0.1', (socket) => socket.close());
  if (settings.time) await page.clock.setFixedTime(new Date(settings.time));
  // Chrome shrinks the window for an instant to capture a page higher than it: once settled, the page no longer hears of
  // it, else it would close its menu or redraw itself. Registered before the page's own listeners.
  await page.addInitScript(() => {
    const quiet = () => { try { return top.beforeAfterStill; } catch { return false; } };
    const hush = (e) => { if (quiet()) e.stopImmediatePropagation(); };
    addEventListener('resize', hush, true);
    const media = window.matchMedia;
    window.matchMedia = (query) => {
      const list = media.call(window, query);
      list.addEventListener('change', hush);
      return list;
    };
    window.ResizeObserver = class extends ResizeObserver {
      constructor(listener) { super(function heard(...a) { if (!quiet()) listener.apply(this, a); }); }
    };
  });
  if (settings.beforePage) await settings.beforePage(page, profile.scheme);
  const answer = await page.goto(servers[side] + url, { timeout: 30000 });
  if (answer && answer.status() >= 400) {
    throw Object.assign(new Error(`adresse ${url} : ${answer.status()}`), { missing: [404, 410].includes(answer.status()) });
  }
  return it;
};

// Run in each frame: what the browser defers is shown, nothing moves, and what only a script can tell is written on the
// element for the reading. The style sheet goes in by a way that the page's own security rule does not refuse.
const settleFrame = async (only) => {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync('*{content-visibility:visible!important}*,*::before,*::after{transition:none!important}');
  const all = [];
  const walk = (root) => {
    root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheet];
    for (const a of root.getAnimations()) { try { a.finish(); } catch { a.cancel(); } }
    for (const e of root.querySelectorAll('*')) { all.push(e); if (e.shadowRoot) walk(e.shadowRoot); }
  };
  walk(document);
  const pause = (ms) => new Promise((done) => { setTimeout(done, ms); });
  for (const e of all) if (e.loading === 'lazy') e.loading = 'eager';
  await Promise.race([Promise.all(all.filter((e) => e.localName === 'img').map((e) => e.decode().catch(() => {}))), pause(5000)]);
  const height = () => document.documentElement.scrollHeight;
  for (let same = 0, last = -1; same < 3;) {
    same = height() === last ? same + 1 : 0;
    last = height();
    await pause(150);
  }
  if (window === top) scrollTo({ left: 0, top: 0, behavior: 'instant' });
  const full = height();
  // Everything is read before anything is written: the page is laid out once, not at each element.
  const changes = [];
  const folded = [];
  for (const e of all) {
    const { position } = getComputedStyle(e);
    if (e.localName === 'details') {
      const inner = getComputedStyle(e, '::details-content');
      // Chrome still says `hidden` for a box that cannot skip what it holds, and shows it.
      if (inner.contentVisibility === 'hidden' && !/^(contents|inline|ruby.*|(inline-)?table|table-(row|column|header|footer).*)$/.test(inner.display)) folded.push(e);
    }
    const marks = [];
    // A bar stuck to an edge takes back its own place, one fixed at the bottom goes to the end of the page: neither hides
    // what is under it in the picture of the whole page.
    if (position === 'sticky') {
      changes.push([e, { position: 'relative', inset: 'auto' }]);
      marks.push('sticky');
    } else if (position === 'fixed' && window === top && full > innerHeight) {
      const box = e.getBoundingClientRect();
      if (box.height && box.top > innerHeight / 3 && Math.abs(box.bottom - innerHeight) < 40) {
        changes.push([e, { translate: `0 ${full - innerHeight}px` }]);
        marks.push('bottom');
      }
    }
    if (e.placeholder && !e.value) {
      const own = getComputedStyle(e, '::placeholder');
      marks.push(own.color, own.opacity, own.font);
    }
    if (e.localName === 'canvas') {
      let sum = 0;
      try { for (const c of e.toDataURL()) sum = (Math.imul(sum, 31) + c.charCodeAt(0)) | 0; } catch { /* drawn from elsewhere: unreadable */ }
      marks.push(sum);
    }
    if (marks.length) changes.push([e, {}, marks.join(' ')]);
  }
  for (const e of folded) e.setAttribute('data-before-after-folded', '');
  for (const [e, style, marks] of changes) {
    for (const [name, value] of Object.entries(style)) e.style.setProperty(name, value, 'important');
    if (marks) e.setAttribute('data-before-after', marks);
  }
  if (only && window === top) document.querySelector(only)?.setAttribute('data-before-after-root', '');
};
const settle = async (it, view) => {
  const { page } = it;
  if (view.steps) await view.steps(page);
  // A frame that never loads would answer nothing, for ever.
  const inFrames = (task, argument, wait) => Promise.all(page.frames().map((f) => Promise.race([
    f.evaluate(task, argument).catch((e) => { if (f === page.mainFrame()) throw e; }),
    new Promise((done) => { setTimeout(done, wait).unref(); })])));
  await inFrames(() => document.fonts.ready.then(() => {}), null, 5000);
  await page.waitForTimeout(WAIT);
  await inFrames(settleFrame, view.element, 10000);
  await page.evaluate(() => { window.beforeAfterStill = true; });
  await Promise.all(it.waiting);
  it.cdp = await page.context().newCDPSession(page);
  it.props = await properties(page);
  await reread(it);
  if (view.element && !it.list.some((e) => e.root)) throw new Error(`élément ${view.element} introuvable`);
  if (it.list.map((e) => e.label).join('').length < 5) throw new Error('page vide');
  return it;
};
// The elements, and the rectangle of the picture they are placed in.
const reread = async (it) => {
  it.list = await read(it.cdp, it.props, it.bodies);
  [it.x, it.y] = [0, 0];
  [it.w, it.h] = await it.page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.scrollHeight]);
  if (!it.list.some((e) => e.root)) return;
  it.list = it.list.filter((e) => e.root);
  const [{ x, y, w, h }] = it.list;
  Object.assign(it, { x: Math.floor(x), y: Math.floor(y), w: Math.ceil(x + w) - Math.floor(x), h: Math.ceil(y + h) - Math.floor(y) });
};

// --- What changes on one screen ------------------------------------------------------------------------------------

let serial = 0;
const shot = async (it, options) => {
  const file = path.join(out, `${serial++}.png`);
  await it.page.screenshot({ path: file, animations: 'disabled', caret: 'hide', ...options });
  return file;
};
const whole = async (it) => {
  const files = [];
  const seen = Math.min(it.h, MAX_HEIGHT);
  for (let y = 0; y < seen; y += TILE) {
    files.push(await shot(it, { fullPage: true, clip: { x: it.x, y: it.y + y, width: it.w, height: Math.min(TILE, seen - y) } }));
  }
  return { files, width: it.w, height: it.h, seen };
};
const boxIn = (it, e) => [e.seen[0] - it.x, e.seen[1] - it.y, e.seen[2] - e.seen[0], e.seen[3] - e.seen[1]];
const onScreen = (e) => e.shown && (e.seen[2] - e.seen[0]) * (e.seen[3] - e.seen[1]) > 4 && e.seen[2] > e.seen[0];
const named = (e) => `« ${e.label || `${e.name.toLowerCase()} sans texte`} »`;

// Seen on both sides, or on one when the other shows nothing at all (a bar at 0 %, before it fills or once it has emptied).
const moveSeen = ({ a, b }, here, there) => (here ? there || b.shown === false : there && a.shown === false);
// As boxes on each side: full when new, changed or gone, dashed when it only moved or took another size.
const frames = (before, after, found, visible) => {
  const strip = (it, e) => { const [x, y, w, h] = boxIn(it, e); const low = Math.min(h, Math.max(4, e.low)); return [x, y + h - low, w, low]; };
  const moves = found.moved.filter((m) => moveSeen(m, visible(before, m.a), visible(after, m.b)));
  const side = (it, key, full) => ({ full: full.filter((c) => visible(it, c[key])).map((c) => boxIn(it, c[key])),
    dashed: moves.filter((m) => visible(it, m[key])).map((m) => (m.strip && visible(before, m.a) && visible(after, m.b) ? strip : boxIn)(it, m[key])) });
  return [side(before, 'a', found.gone), side(after, 'b', found.fresh)];
};
// The same things on both sides: `leaves`, whose pictures are compared too, and `links`, which tie the scrolling of both pages.
const alike = (before, after, found) => {
  // Under a bar fixed over the page, the picture is the one of the bar.
  const covered = (it) => {
    const bars = it.list.filter((e) => e.fixed && !e.parent?.fixed && onScreen(e)).map((e) => e.seen);
    return ({ fixed, seen: s }) => !fixed && bars.some((b) => b[0] < s[2] && s[0] < b[2] && b[1] < s[3] && s[1] < b[3]);
  };
  const under = [covered(before), covered(after)];
  const moved = new Set(found.moved.map((m) => m.b));
  const [leaves, links] = [[], []];
  for (const pair of found.pairs) {
    const [a, b] = pair;
    if (!onScreen(a) || !onScreen(b) || b.inside) continue;
    const [p, q] = [boxIn(before, a), boxIn(after, b)];
    if (!b.fixed && (!links.length || (p[1] > links.at(-1)[0] && q[1] > links.at(-1)[1]))) {
      const slide = ([y, z]) => z - y;
      if (links.length > 1 && [links.at(-1), links.at(-2)].every((l) => slide(l) === q[1] - p[1])) links.pop();
      links.push([p[1], q[1]]);
    }
    const whole1 = pair.every((e, i) => e.seen[2] - e.seen[0] >= e.w - 1 && e.seen[3] - e.seen[1] >= e.h - 1 && !under[i](e));
    if (!b.kids && !moved.has(b) && whole1) leaves.push([p[0], p[1], q[0], q[1], Math.min(p[2], q[2]), Math.min(p[3], q[3])]);
  }
  return { leaves, links };
};

// Changes that the whole page does not show, because they stand further in a list, a window or a table that scrolls: each
// is brought into view on both sides, as a person would, and the window is captured.
const nearby = async (before, after, found) => {
  const mine = (c) => [found.fresh.includes(c) ? null : c.a, found.gone.includes(c) ? null : c.b].filter(Boolean);
  const all = [...found.fresh, ...found.gone, ...found.moved];
  let left = all.filter((c) => mine(c).some((e) => e.shown && !onScreen(e)));
  const shots = [];
  const inWindow = (it, e) => {
    if (!onScreen(e)) return false;
    const [x, y, w, h] = boxIn(it, e);
    return x < it.w && y < it.h && x + w > 0 && y + h > 0;
  };
  while (left.length && shots.length < MAX_NEAR) {
    const current = [];
    for (const [it, e] of [[before, left[0].a], [after, left[0].b]]) {
      const target = e?.isText ? e.parent : e;
      if (target) await it.cdp.send('DOM.scrollIntoViewIfNeeded', { backendNodeId: target.id }).catch(() => {});
      await it.page.waitForTimeout(150);
      await reread(it);
      const [x, y, w, h] = await it.page.evaluate(() => [scrollX, scrollY, innerWidth, innerHeight]);
      Object.assign(it, { x, y, w, h });
      current.push(new Map(it.list.map((n) => [n.id, n])));
    }
    // The same changes, where they stand now.
    const now = (c) => ({ ...c, a: current[0].get(c.a?.id) ?? { seen: [0, 0, 0, 0] }, b: current[1].get(c.b?.id) ?? { seen: [0, 0, 0, 0] } });
    const seen = new Set(left.filter((c) => {
      const m = now(c);
      const [here, there] = [inWindow(before, m.a), inWindow(after, m.b)];
      return found.fresh.includes(c) ? there : found.gone.includes(c) ? here : moveSeen(m, here, there);
    }));
    if (!seen.size) break; // a menu that closes, a cover: no gesture shows it
    left = left.filter((c) => !seen.has(c));
    const places = frames(before, after, { fresh: found.fresh.map(now), gone: found.gone.map(now), moved: found.moved.map(now) }, inWindow);
    const [one, other] = await Promise.all([before, after].map(async (it, i) => ({ files: [await shot(it)], width: it.w, height: it.h, seen: it.h, ...places[i] })));
    shots.push({ before: one, after: other });
  }
  const among = (kind) => left.filter((c) => kind.includes(c)).length;
  return { shots, count: Math.max(among(found.fresh), among(found.gone)) + among(found.moved), left: [...new Set(left.map((c) => named(mine(c).at(-1))))] };
};

const captures = []; // one per screen and profile, in any order
const unread = new Set();
const dead = new Set(); // links that lead nowhere on both sides
const shown = new Set(); // undeclared screens that change, in the page or only named
const capture = async ({ view, profile }) => {
  const result = { name: view.name, profile: profile.name, scale: profile.scale, errors: [], notes: [] };
  if (!view.found) captures.push(result);
  const opened = [];
  const work1 = async () => {
    const load = (side) => open(side, view.url, profile, opened).then((it) => settle(it, view)).catch((e) => ({ failed: short1(e), missing: e.missing }));
    const [before, after] = await Promise.all(['before', 'after'].map(load));
    const same = () => {
      const place = (e) => (e.shown ? [e.dx, e.isText ? 0 : e.w, e.gap, e.low].map(Math.round).join() : '');
      return before.failed === after.failed && (before.failed || (before.list.length === after.list.length
        && before.list.every((e, i) => e.sig === after.list[i].sig && place(e) === place(after.list[i]))));
    };
    const identical = same();
    const words = (e) => e.replace(/\d+/g, ''); // the port of the server, a line number: the same error
    const already = new Set((before.errors ?? []).map(words));
    result.errors = (after.errors ?? []).filter((e) => !already.has(words(e)));
    if (view.found) {
      if (before.failed && identical) {
        (after.missing ? dead : unread).add(view.url);
        return;
      }
      if (identical && !result.errors.length) return;
      shown.add(view.url);
      if ([...shown].indexOf(view.url) >= MAX_FOUND) return;
      captures.push(result);
    }
    if (after.failed) throw new Error(after.failed);
    if (profile.name === 'desktop') {
      result.anchors = await after.page.evaluate(() => [...document.querySelectorAll('a[href]')].filter((a) => {
        if (a.origin !== location.origin || a.hasAttribute('download')) return false;
        // An anchor that only goes down this same page is not another screen; one that opens a hidden part is.
        const here = a.hash && a.pathname + a.search === location.pathname + location.search;
        return !(here && document.getElementById(decodeURIComponent(a.hash.slice(1)))?.checkVisibility());
      }).map((a) => (a.pathname + a.search + a.hash).slice(1)));
    }
    result.after = await whole(after);
    if (before.failed) {
      result.fresh = before.missing ? 'nouveau' : `pas d'avant : ${before.failed}`;
      return;
    }
    // The base is read a second time: what differs then moves by itself.
    const again = identical ? before : await load('again');
    const found = changes(before.list, (again.failed ? before : again).list, after.list, fs.mkdtempSync(path.join(work, 'c')));
    result.before = await whole(before);
    frames(before, after, found, (it, e) => onScreen(e)).forEach((boxes, i) => Object.assign([result.before, result.after][i], boxes));
    Object.assign(result, alike(before, after, found));
    const covert = (list) => list.filter((e) => !e.shown && (e.label || (!e.isText && !e.empty)));
    const [won1, lost1] = [covert(found.fresh.map((c) => c.b)), covert(found.gone.map((c) => c.a))];
    const unseen = [...won1, ...lost1];
    if (unseen.length) result.notes.push(`${Math.max(won1.length, lost1.length)} changement(s) dans ce qui ne se voit pas : ${named(unseen.find((e) => e.label) ?? unseen[0])}`);
    const restless = found.restless.filter((e) => e.shown);
    if (restless.length) result.notes.push(`${restless.length} texte(s) qui change(nt) à chaque lecture, non comparé(s) : ${named(restless[0])}`);
    const [lost, won] = [[before, after], [after, before]].map(([one, other]) => Object.keys(one.fonts).filter((f) => !other.fonts[f]).map((f) => one.fonts[f]));
    if (lost.length && won.length) result.font = `police changée : ${won.join(', ')}`;
    const near = await nearby(before, after, found);
    result.near = near.shots;
    if (near.left.length) result.hidden = `${near.count} changement(s) hors de vue, non montré(s) : ${near.left.slice(0, 3).join(', ')}`;
  };
  await inTime(work1()).catch((e) => {
    result.failed = short1(e);
    if (!captures.includes(result)) unread.add(view.url);
  });
  await Promise.all(opened.map((context) => context.close().catch(() => {})));
};
const captureAll = (views) => inParallel(views.flatMap((view) => PROFILES.map((profile) => ({ view, profile }))), capture);
await captureAll(settings.views);

// --- Screens nobody declared ---------------------------------------------------------------------------------------
// Internal links of the compared screens, read in the three presentations; those that differ join the page.

const plain = (url) => url.replace(/index\.html/, '').replace(/#$/, '');
const declared = new Set(settings.views.map((v) => plain(v.url)));
const links = [...new Set(captures.flatMap((c) => c.anchors ?? []).map(plain))]
  .filter((url) => !declared.has(url) && !settings.ignore?.test(url) && !/\.(xml|json|csv|png|jpe?g|webp|svg|txt|md|toml|ico|webmanifest|pdf|zip|gz)$/.test(url));
const tried = links.slice(0, MAX_LINKS);
const readable = (url) => { try { return decodeURI(url); } catch { return url; } };
const alone = tried.map((url) => ({ name: `Écran trouvé seul « ${readable(url)} »`, url, found: true }));
await captureAll(alone);
await Promise.race([browser.close(), new Promise((done) => { setTimeout(done, 5000); })]);

// --- The page ------------------------------------------------------------------------------------------------------

const order = [...settings.views, ...alone].flatMap((v) => PROFILES.map((p) => `${v.name}|${p.name}`));
captures.sort((a, b) => order.indexOf(`${a.name}|${a.profile}`) - order.indexOf(`${b.name}|${b.profile}`));
fs.writeFileSync(path.join(out, 'captures.json'), JSON.stringify({
  title: TITLE, started, base: git('rev-parse', '--short', base), head: git('rev-parse', '--short', process.env.HEAD_SHA || head),
  touched, found: links.length, tried: tried.length, unread: [...unread], dead: [...dead], named: [...shown].slice(MAX_FOUND), oneServer, captures,
}));
cleanUp();
const pageMaker = path.join(path.dirname(fileURLToPath(import.meta.url)), 'page.py');
const done = spawnSync(process.env.PYTHON || 'python3', ['-I', pageMaker, out], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'inherit'] });
if (![0, 3].includes(done.status)) giveUp(`la page n'a pas pu être écrite (${done.status})`);
process.stdout.write(done.stdout, () => process.exit(done.status ? 1 : 0));
