// Screens of this repository compared before and after a pull request (.github/workflows/before-after.yml, called by
// check.yml): the owner's approval page and the comparison page itself, served as files, on made-up data. Their requests
// to GitHub are answered here; nothing leaves the machine. The names of the views are in French, like the comparison.
const SHA = '1'.repeat(40);
const REPO = 'bowler-hats/demo';
const LINK = new URLSearchParams({ v: '1', repo: REPO, rid: '55', pr: '4', sha: SHA });
const ANSWERS = {
  '/search/issues': { total_count: 1, items: [{ number: 4, repository_url: `https://api.github.com/repos/${REPO}` }] },
  [`/repos/${REPO}/pulls`]: [{ number: 4, title: 'A made-up change', head: { sha: SHA }, base: { repo: { id: 55 } } }],
  [`/repos/${REPO}/pulls/4`]: { title: 'A made-up change', head: { sha: '2'.repeat(40) } }, // a newer push: the warning shows
  [`/repos/${REPO}/commits/${SHA}/check-runs`]: { check_runs: [{ id: 1, name: 'verrou', head_sha: SHA, status: 'completed',
    conclusion: 'failure', started_at: '2026-01-05T10:00:00Z', app: { slug: 'github-actions' } }] },
};

// The comparison page filled as page.py does: one screen, a zone changed and one moved.
const picture = (color, moved) => 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600">'
  + `<rect width="800" height="600" fill="#ddd"/><rect x="40" y="40" width="300" height="80" fill="${color}"/><rect x="40" y="${moved}" width="500" height="120" fill="#889"/></svg>`);
const view = (t, p) => ({ t, p, n: 'Une note.', w: 800, wa: 800, wb: 800, ha: 600, hb: 600, A: [[picture('#36c', 200), 600]], B: [[picture('#c63', 300), 600]],
  fa: [[40, 40, 340, 120, 0, 0], [40, 200, 540, 320, 1, 1]], fb: [[40, 40, 340, 120, 0, 0], [40, 300, 540, 420, 1, 1]],
  z: [[40, 40], [200, 300]], l: [[0, 0], [600, 600]] });
const FILL = {
  TITLE: 'Un outil', RESULT: '2 vue(s) changée(s) sur 3, 1 à revoir', NONE: 'Aucune vue changée.', TOTAL: '3',
  ALERTS: '<p class="ko">Panneau · ordinateur : NON COMPARÉ : exemple</p>',
  LIST: '<li class="ko">Panneau · ordinateur : NON COMPARÉ : exemple</li><li class="changed">Accueil · ordinateur : 1 changement(s)</li>',
  DATA: JSON.stringify([view('Accueil · ordinateur', 'desktop'), view('Accueil · téléphone', 'phone')]).replace(/</g, '\\u003c'),
};
const beforePage = async (page) => {
  await page.route('https://api.github.com/**', (route) => {
    const answer = ANSWERS[new URL(route.request().url()).pathname];
    return route.fulfill({ status: answer ? 200 : 404, headers: { 'access-control-allow-origin': '*' }, json: answer ?? {} });
  });
  await page.route('**/before-after/page.html*', async (route) => {
    const answer = await route.fetch();
    return route.fulfill({ response: answer, body: (await answer.text()).replace(/@@([A-Z]+)@@/g, (_, name) => FILL[name] ?? '') });
  });
};
const approve = 'garde/approve/index.html';
export default {
  title: '.github : page d’approbation et page de comparaison',
  // compare.mjs holds a page of its own, shown when nothing could be compared, which no view reaches: changing it asks for a look.
  paths: ['garde/approve', 'before-after/page.html', 'before-after/compare.mjs'],
  root: '.',
  time: '2026-01-05T10:00:00Z',
  limit: 0, // the links of these pages lead to their own modes, declared below
  beforePage,
  views: [
    { name: 'Approbation, liste', url: approve, steps: (page) => page.waitForSelector('#items li') },
    { name: 'Approbation, signature', url: `${approve}?signature#${LINK}`, steps: (page) => page.waitForSelector('#warn:not([hidden])') },
    { name: 'Approbation, création de la passkey', url: `${approve}?creation#register` },
    { name: 'Approbation, lien refusé', url: `${approve}?refus#v=1` },
    { name: 'Comparaison', url: 'before-after/page.html' },
    { name: 'Comparaison, vue d’ensemble', url: 'before-after/page.html?ensemble', steps: (page) => page.click('#ens') },
  ],
};
