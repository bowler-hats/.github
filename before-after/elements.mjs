// What Chrome displays, element by element, and what differs between two such readings. No picture here: a page that
// only slid down, because something was added above, is the same page.
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

export const digest = (data) => createHash('sha1').update(data).digest('hex').slice(0, 16);

// Used values that follow the content or the place (a longer text widens its box): measured apart, relative to neighbours.
// And what only tells where a scroll stops, which no picture shows.
const PLACE = new RegExp('^(--.*|scroll-(behavior|margin|padding).*|width|height|top|left|right|bottom|(min-|max-)?(inline|block)-size|inset.*|margin.*|perspective-origin'
  + '|transform-origin|grid-template.*|(padding|border)-(block|inline).*|-webkit-locale|d|x|y|cx|cy|r|rx|ry)$');
const UNSEEN = /^(id|class|style|role|tabindex|aria-.*|data-.*|on.*|xmlns.*)$/; // attributes of a drawing that draw nothing
const GEOMETRY = /^(d|points|transform|viewBox|[xy][12]?|c[xy]|r[xy]?|width|height|offset|d[xy]|text(Path)?Length|stroke-dash.*)$/;
const NUMBER = /-?\d*\.?\d+(e-?\d+)?/g;
const DEFINES = /^(defs|marker|symbol|clipPath|mask|pattern|filter|linearGradient|radialGradient)$/i;
const HUGE = [-1e9, -1e9, 1e9, 1e9];
const cut = (a, b) => [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
const area = ([x, y, right, bottom]) => Math.max(0, right - x) * Math.max(0, bottom - y);

export const properties = async (page) => (await page.evaluate(() => [...getComputedStyle(document.body)])).filter((p) => !PLACE.test(p));

// Every displayed element, in the order of the document, frames and encapsulated parts included: `sig` is all that makes
// its look (text, computed styles, drawing, state, bytes of its pictures), the rest is where it stands.
export async function read(cdp, props, bodies) {
  const { documents, strings: S } = await cdp.send('DOMSnapshot.captureSnapshot', { computedStyles: props });
  S[-1] = ''; // the snapshot gives -1 for whatever is empty: an attribute (`<path stroke-dasharray="">`), a typed value, a text
  const at = Object.fromEntries(props.map((name, i) => [name, i]));
  const file = (url) => bodies.get(url) ?? (/^data:/.test(url) ? digest(url) : /^blob:/.test(url) ? 'blob' : url.split('/').pop());
  const out = [];
  const holders = new Map([[0, null]]); // document > the element that holds it
  const PAGE = [0, 0, documents[0].contentWidth, documents[0].contentHeight]; // no gesture shows anything beyond
  documents.forEach(({ nodes: n, layout }, number) => {
    const holder = holders.get(number);
    if (holder === undefined) return; // a frame that is not displayed
    const rare = (r) => new Map((r?.index ?? []).map((i, k) => [i, r.value ? r.value[k] : true]));
    const text = (r) => { const all = rare(r); return (i) => (all.has(i) ? S[all.get(i)] : ''); };
    const [value, area2, source, pseudo] = [text(n.inputValue), text(n.textValue), text(n.currentSourceURL), text(n.pseudoType)];
    const [checked, selected, frames] = [rare(n.inputChecked), rare(n.optionSelected), rare(n.contentDocumentIndex)];
    const names = n.nodeName.map((i) => S[i]);
    const attributes = (i) => { const a = n.attributes[i] ?? []; return a.flatMap((_, k) => (k % 2 ? [] : [[S[a[k]], S[a[k + 1]]]])); };
    // The snapshot does not lay out the text of a list: it goes to each option on the screen, or to the list when it is closed
    // and shows only its chosen option.
    const written = new Map();
    n.nodeType.forEach((type, i) => {
      if (type !== 3) return;
      let up = n.parentIndex[i];
      while (up >= 0 && names[up] !== 'OPTION') up = n.parentIndex[up];
      if (up >= 0) written.set(up, (written.get(up) ?? '') + S[n.nodeValue[i]]);
    });
    const laid = new Set(layout.nodeIndex);
    const listed = new Map();
    names.forEach((name, i) => {
      if (!/^OPT(ION|GROUP)$/.test(name) || !(laid.has(i) || (name === 'OPTION' && selected.has(i)))) return;
      let up = i;
      while (!laid.has(i) && up >= 0 && names[up] !== 'SELECT') up = n.parentIndex[up];
      const label = attributes(i).find(([a]) => a === 'label')?.[1] || (written.get(i) ?? '').trim().replace(/\s+/g, ' ');
      listed.set(up, (listed.get(up) ?? '') + label);
    });
    const drawn = (i) => attributes(i).filter(([name]) => !UNSEEN.test(name)).join(' ');
    // Of a drawing: the svg that holds the node, and whether the node only defines something (a gradient, a marker).
    const svg = names.map((name) => (name.toLowerCase() === 'svg' ? { own: true, defs: '' } : null));
    const defines = [];
    names.forEach((name, i) => {
      const up = n.parentIndex[i];
      svg[i] = svg[i] ?? (up >= 0 && svg[up] ? { root: svg[up].root ?? svg[up] } : null);
      defines[i] = svg[i]?.root && (DEFINES.test(name) || defines[up]);
      if (defines[i]) svg[i].root.defs += `${name} ${drawn(i)} ${S[n.nodeValue[i]]}\n`;
    });
    // What a closed block holds, except its title: Chrome gives it the places of its last layout, though it shows none of it.
    // `data-before-after-folded` is written by the settling: a style can show the content of a closed block.
    const folded = [];
    const titled = new Set();
    names.forEach((name, i) => {
      const up = n.parentIndex[i];
      if (up < 0) return;
      const block = names[up] === 'DETAILS' ? attributes(up).map(([a]) => a) : [];
      const title = block.length && name === 'SUMMARY' && !titled.has(up);
      if (title) titled.add(up);
      folded[i] = folded[up] || (block.includes('data-before-after-folded') && !block.includes('open') && !title && !/^::(before|after|marker)$/.test(name));
    });
    const known = new Map();
    const look = (k, mark = '', only = /./) => digest(layout.styles[k].map((s, p) => (!only.test(props[p]) || (props[p] === 'translate' && mark.startsWith('bottom')) ? '' : S[s])).join(';')
      .replace(/url\("([^"]+)"\)/g, (m, u) => file(u)));
    let canvas = ''; // the background of <html>, which is the one of the whole page: read as the one of <body>
    layout.nodeIndex.forEach((i, k) => {
      const name = names[i];
      if (name === 'HTML') canvas = look(k, '', /^background/);
      if (/^(#document|HTML)$/.test(name) || defines[i] || folded[i]) return;
      let up = n.parentIndex[i];
      while (up >= 0 && !known.has(up)) up = n.parentIndex[up];
      const parent = known.get(up) ?? holder;
      if (pseudo(i) === 'marker' || name === '::marker') {
        // The bullet of a list belongs to its line. Not its number, which an added line changes on all that follow.
        if (!parent || parent.isText) return;
        const bullet = look(k);
        for (const key of ['shape', 'sig']) parent[key] = `${bullet} ${parent[key]}`;
        const [x, y, w, h] = layout.bounds[k];
        const [inX, inY] = holder ? [holder.inX, holder.inY] : [0, 0];
        const seen = cut(parent.view, [x + inX, y + inY, x + inX + w, y + inY + h]);
        if (area(seen) && area(parent.seen)) parent.seen = [Math.min(seen[0], parent.seen[0]), Math.min(seen[1], parent.seen[1]), Math.max(seen[2], parent.seen[2]), Math.max(seen[3], parent.seen[3])];
        return;
      }
      const isText = n.nodeType[i] === 3;
      const [x, y, w, h] = layout.bounds[k];
      const style = layout.styles[k].map((s) => S[s]);
      const css = (p) => (isText ? '' : style[at[p]]);
      const [left, top] = holder ? [x + holder.inX, y + holder.inY] : [x, y];
      const box = [left, top, left + w, top + h];
      const fixed = css('position') === 'fixed';
      const base = (!fixed || holder) && parent ? parent : { hard: PAGE, view: PAGE };
      const overflow = css('overflow-x') + css('overflow-y');
      const element = { id: n.backendNodeId[i], name, isText, depth: (parent?.depth ?? 0) + 1, fixed: fixed || Boolean(parent?.fixed), out: fixed || css('position') === 'absolute',
        parent, x: left, y: top, w, h, kids: 0, inside: Boolean(svg[i]?.root), root: attributes(i).some(([a]) => a === 'data-before-after-root') || Boolean(parent?.root) };
      element.clear = (parent?.clear ?? true) && css('opacity') !== '0';
      element.hidden = isText ? parent?.hidden : css('visibility') !== 'visible';
      // `hard`: what no gesture shows beyond, nothing at all inside a scroller that is itself out of reach. `view`: what is
      // on the screen before anything is scrolled.
      const mine = cut(base.hard, box);
      element.shown = element.clear && !element.hidden && area(mine) > 4;
      const scrolls = /auto|scroll/.test(overflow) || frames.has(i);
      const holds = name !== 'BODY' && (scrolls || /hidden|clip/.test(overflow));
      element.hard = !holds ? base.hard : !scrolls ? mine : area(mine) > 4 ? HUGE : [0, 0, 0, 0];
      element.view = holds ? cut(base.view, box) : base.view;
      element.seen = cut(base.view, box);
      element.label = isText ? S[layout.text[k]].trim().slice(0, 40) : '';
      const mark = attributes(i).find(([a]) => a === 'data-before-after')?.[1] ?? '';
      element.shape = [name, pseudo(i), isText ? '' : look(k, mark), name === 'BODY' ? canvas : '', mark, svg[i] ? drawn(i) : attributes(i).filter(([a]) => /^(placeholder|start|reversed|value)$/.test(a) && !(a === 'value' && name !== 'LI')).join(), source(i) && file(source(i)),
        svg[i]?.own ? digest(svg[i].defs) : '', checked.has(i), selected.has(i)].join('\t').replace(/\n/g, ' ');
      element.sig = `${element.shape}\t${(isText ? S[layout.text[k]] : '') + value(i) + area2(i) + (listed.get(i) ?? '')}`.replace(/\n/g, '⏎');
      element.bottom = mark.startsWith('bottom');
      if (frames.has(i)) {
        const side = (p) => parseFloat(css(p)) || 0;
        Object.assign(element, { inX: left + side('border-left-width') + side('padding-left'), inY: top + side('border-top-width') + side('padding-top') });
        holders.set(frames.get(i), element);
      }
      known.set(i, element);
      // Of a drawing, the figures apart: a script that computes them from the time gives 261.8302430 then 261.8302431.
      const geometry = svg[i] ? attributes(i).filter(([a]) => GEOMETRY.test(a)).map(([, v]) => v).join(' ') : '';
      element.figures = (geometry.match(NUMBER) ?? []).map(Number);
      element.outline = geometry ? element.sig.replace(drawn(i), attributes(i).map(([a, v]) => (UNSEEN.test(a) ? '' : a + (GEOMETRY.test(a) ? v.replace(NUMBER, '') : v))).join()) : '';
      // Its place: beside its parent's edge, and below what precedes it. Out of the flow, from its parent's edges.
      const [px, py, pw, ph] = parent ? [parent.x, parent.y, parent.w, parent.h] : [0, 0, 0, 0];
      element.empty = !w && !h; // white space, an empty pseudo-element: it stands nowhere
      element.before = element.out || element.empty ? null : parent?.last ?? null;
      element.dx = element.empty ? 0 : left - px;
      // Side by side, it is measured from the top of its neighbour, whose height is its own affair.
      element.beside = Boolean(element.before && top < element.before.y + element.before.h - 1);
      element.gap = element.bottom || element.empty ? 0 : element.out ? top - py
        : top - (element.before ? element.before.y + (element.beside ? 0 : element.before.h) : py);
      if (element.out && !element.bottom) { element.dxEnd = px + pw - left - w; element.gapEnd = py + ph - top - h; }
      if (parent && !element.inside && !element.empty) {
        parent.kids += 1;
        if (!element.out) { parent.last = element; parent.end = Math.max(parent.end ?? -1e9, top + h); }
      }
      out.push(element);
    });
  });
  // The room left under the last thing it holds; its whole height when it holds nothing.
  for (const e of out) e.low = e.end === undefined ? e.h : e.y + e.h - e.end;
  return out;
}

// The two readings aligned by git: what is new, what is gone, what is the same thing at another place.
export function compare(before, after, folder) {
  const files = ['a.txt', 'b.txt'].map((f) => path.join(folder, f));
  [before, after].forEach((list, i) => fs.writeFileSync(files[i], list.map((e) => `${e.sig}\n`).join('')));
  let diff = '';
  try {
    execFileSync('git', ['diff', '--no-index', '--no-ext-diff', '--no-color', '--histogram', '-U0', ...files],
      { encoding: 'utf8', maxBuffer: 1 << 30, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null' } });
  } catch (e) {
    if (e.status !== 1) throw e;
    diff = e.stdout;
  }
  const [pairs, hunks, mate] = [[], [], new Map()];
  let [i, j] = [0, 0];
  const same = (to) => { while (i < to) { mate.set(after[j], before[i]); pairs.push([before[i++], after[j++]]); } };
  // Two drawings whose figures differ by less than a thousandth of their size are the same one.
  const near = (a, b) => {
    const limit = Math.max(...a.figures.map(Math.abs), 0) / 1000;
    return a.outline && a.outline === b.outline && a.figures.length === b.figures.length && a.figures.every((v, k) => Math.abs(v - b.figures[k]) <= limit);
  };
  for (const m of diff.matchAll(/^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/gm)) {
    const [gone, fresh] = [Number(m[2] ?? 1), Number(m[4] ?? 1)];
    let start = Number(m[1]) - (gone ? 1 : 0);
    if (!gone || !fresh) {
      // A line added among lines of one look may read as « its text, then the next line »: slide up to its own beginning.
      const [list, from, floor] = gone ? [before, start, i] : [after, j + start - i, j];
      let up = 0;
      for (let k = 1; from - k >= floor && list[from - k].sig === list[from - k + gone + fresh].sig; k++) if (list[from - k].depth < list[from - up].depth) up = k;
      start -= up;
    }
    same(start);
    const twins = gone === fresh ? [...Array(gone).keys()].filter((k) => near(before[i + k], after[j + k])) : [];
    for (const k of twins) { mate.set(after[j + k], before[i + k]); pairs.push([before[i + k], after[j + k]]); }
    const others = (e, k) => !twins.includes(k);
    hunks.push({ gone: before.slice(i, i + gone).filter(others), fresh: after.slice(j, j + fresh).filter(others), a: before[i] ?? before[i - 1], b: after[j] ?? after[j - 1] });
    i += gone;
    j += fresh;
  }
  same(before.length);
  const off = (a, b) => Math.abs(a - b) > 1;
  const moved = [];
  for (const [a, b] of pairs) {
    if (b.inside) continue; // inside a drawing, its own attributes tell its place
    const neighbours = a.before ? mate.get(b.before) === a.before : !b.before;
    const across = off(a.dx, b.dx) && (a.dxEnd === undefined || off(a.dxEnd, b.dxEnd)) && !(b.isText && !neighbours);
    const down = (off(a.gap, b.gap) || a.beside !== b.beside) && neighbours && (a.gapEnd === undefined || off(a.gapEnd, b.gapEnd));
    const size = !b.isText && off(a.w, b.w);
    const low = off(a.low, b.low) && b.name !== 'BODY';
    if (across || down || size || (low && !b.kids)) moved.push({ a, b });
    else if (low) moved.push({ a, b, strip: true });
  }
  return { pairs, hunks, moved };
}

// What differs between two readings of the base moves by itself: its text is left out, everything else still counts.
export function changes(before, again, after, folder) {
  const alone = compare(before, again, folder);
  const twin = new Map(alone.hunks.flatMap(({ gone, fresh }) => gone.map((e, k) => [e, gone.length === fresh.length ? fresh[k] : null])));
  const drifts = new Set(alone.moved.map(({ a }) => a));
  const { pairs, hunks, moved } = compare(before, after, folder);
  const found = { fresh: [], gone: [], restless: [], moved: moved.filter(({ a }) => !drifts.has(a)), pairs: pairs.filter(([a]) => !drifts.has(a)) };
  for (const { gone, fresh, a, b } of hunks) {
    const calm = gone.length === fresh.length ? gone.map((e, k) => twin.get(e) && (e.shape === fresh[k].shape || twin.get(e).sig === fresh[k].sig)) : [];
    gone.forEach((e, k) => (calm[k] ? found.restless.push(e) : found.gone.push({ a: e, b })));
    fresh.forEach((e, k) => calm[k] || found.fresh.push({ a, b: e }));
  }
  // Digits that change push what holds them, and what follows them, by a few pixels.
  const holders = new Set(found.restless.map((e) => e.parent));
  found.moved = found.moved.filter(({ a, b }) => !(holders.has(a) || holders.has(a.parent)) || Math.max(Math.abs(a.dx - b.dx), Math.abs(a.w - b.w), 2 * Math.abs(a.gap - b.gap)) > 24);
  return found;
}
