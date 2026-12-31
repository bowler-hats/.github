# Before and after

What a pull request changes on screen: the same screens of the base and of the branch merged with it, read and captured by a script, compared element by element, in one page. The page shows each changed screen **whole**, before and after, with a full frame around what is new, changed or gone, a dashed one around what moved or took another size, linked scrolling, an overview that fits the window, and a phone view. No model takes part; nothing is committed, and nothing leaves the repository: GitHub keeps the page 7 days as an artifact and opens it in the browser.

`.github/workflows/before-after.yml` runs it at each push to a pull request that changes a displayed file. The link is in the run's summary, and `tools/pret.sh` prints it before it merges, saying when something needs a look (the file is then named `before-after-to-check.html`). The page and its messages are in French, the language of the person who reads them.

It informs, it never judges: a red check would hold every merge, so the job passes even when a screen could not be compared, or when a step fails (a registry that does not answer, a full quota). That is written first in the summary and at the top of the page, never as "nothing changed": `NON COMPARÉ` (address in error, empty page, conflict, failed build or server), `À VÉRIFIER` (displayed files change and no compared screen does: a screen is probably missing), or a new script error.

A new screen has no before: it is shown whole, alone.

## Calls

One job in the repository's own check workflow, **on the machine that this workflow already uses**: no secret, no new runner, no signature. The job stays out of what `check` needs. With a fixed machine:

```yaml
  before-after:
    if: github.event_name == 'pull_request'
    uses: bowler-hats/.github/.github/workflows/before-after.yml@<commit> # <version tag>
    permissions:
      contents: read
    with:
      settings: tests/before-after.mjs
      runner: '["self-hosted", "docker"]'
```

Where a job of that workflow already chooses the machine (output `runner`, as JSON), the call reads its answer:

```yaml
  before-after:
    needs: runner
    if: github.event_name == 'pull_request'
    uses: bowler-hats/.github/.github/workflows/before-after.yml@<commit> # <version tag>
    permissions:
      contents: read
    with:
      settings: tests/before-after.mjs
      runner: ${{ needs.runner.outputs.runner }}
```

A public repository always runs on GitHub's machines, whatever it passes. When the self-hosted machine is off, the job does what the repository's check does: it goes to GitHub where the repository chooses its machine, it waits where the machine is fixed.

The pull request's code runs in this job (its build, its server, its pages), beside a read-only token that is not kept on disk: never pass it a secret, and never call it from a workflow that a fork can start with rights (`pull_request_target`, `workflow_run`; the job refuses any event but `pull_request`).

One call per repository: two calls would leave two pages under one name.

## Settings

One file in a folder that never takes a version (`tests/`, `tools/` or `dev/`), read from the pull request merged with its base:

```js
export default {
  title: 'My tool',
  paths: ['web', 'templates'],                  // files that change what is displayed: the job runs for these only
  prepare: 'npm ci --ignore-scripts',           // optional: run in each of the two states
  root: 'site',                                 // folder to serve as it is, or:
  serve: 'node tests/frozen-server.mjs',        // command that prints http://127.0.0.1:<port>
  views: [
    { name: 'Accueil', url: '' },
    { name: 'Fenêtre d’achat', url: '#shop', element: '#dialog', steps: async (page) => { await page.click('#buy'); } },
  ],
};
```

| Key | Default | Meaning |
|---|---|---|
| `views[].steps`, `views[].element` | none | Playwright actions once the page is loaded; the only element to capture |
| `time` | the real time | fixed date and time of the pages; without it, a displayed hour changes by itself |
| `wait` | 900 | milliseconds after the load and the steps |
| `beforePage(page, scheme)` | none | before the page loads: a theme kept in the storage, for example |
| `ignore`, `limit` | none, 40 | links that are not screens; most links tried (beyond, the page asks for a look) |
| `maxHeight` | 250000 | height shown, in CSS pixels; a longer page asks for a look. Beyond 30,000, what is far from any change is shown at half definition |

How it compares: Chrome gives the list of the elements of the page with all their computed styles, texts and images, inner frames included; what is on one side only is a change, and what follows it, only pushed down, is not. An element found again is then compared by picture, which catches what the reading does not know. An icon or a chart is compared to a thousandth of its size.

Known limits; none passed over a change in the trials, but a frame can mislead or a change be reported for nothing (GH-158): a block that unfolds while a part of it already showed (a border, a first line) is counted, but framed by a thin line at its bottom instead of whole; in an open list, a chosen option that is itself hidden counts as a change when its text changes; so does an attribute added empty (`stroke-dasharray=""`) or a `label` only reindented. In a part that scrolls, a change that no scrolling reaches keeps the next ones from being shown: the page then names them and asks for a look. To review, not to patch again, the day one of the first two misleads someone on a real pull request.

A change further down in what scrolls inside a screen (a window, a list, a wide table) is brought into view on both sides and shown beside the screen, « amené à l'écran », three times at most per screen; what no gesture reaches is named, and asks for a look. A change in what is not displayed (a hidden text) is named only. What a closed `details` block holds is not read at all, since Chrome gives it places it no longer has: a view that must show it opens the block in its `steps`. In a closed shadow root, that content is still read, and may be reported as moved. In the picture of the whole page, a sticky bar takes back its own place, and a bar fixed at the bottom goes to the end of the page, so that neither hides what is under it.

Data is made up or frozen, never live, and so is the clock of a server: `time` freezes the browser only. The second "before" comes from a second start of the server, in the same folder. Requests and sockets outside the machine are cut. Each view is captured on a computer, on a phone and in the dark theme. Internal links of these views are tried too, in the same three presentations, and up to 8 undeclared screens that change join the page; the others are named, and ask for a look. After 12 minutes (`BEFORE_AFTER_MINUTES`), the page is made of what is done, and the rest is said not compared. A screen that differs has its "before" read a second time, to set aside what moves by itself.

## By hand

```sh
npm ci --ignore-scripts                          # in this folder, once
python3 -m venv <venv> && <venv>/bin/pip install --require-hashes -r requirements.txt
PYTHON=<venv>/bin/python node compare.mjs <repository> origin/main HEAD <settings.mjs> <output folder>
```

Then open `page.html`. `CHROME` names another browser than the installed Google Chrome. Tests: `CHROME=… PYTHON=… python3 -m unittest discover -s before-after/tests`, about four minutes.
