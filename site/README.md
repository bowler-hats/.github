# The site of a guide

The user guide of a repository, laid out to be read: a menu, a search, light and dark colours, a phone view. Its `guide/` folder stays the only source, read on GitHub as on the site, and each public repository publishes its own at its own address, `https://<owner>.github.io/<repository>/`.

```mermaid
flowchart LR
  A[A pull request<br/>changes guide/] --> B[Its links<br/>are checked] --> C[Merge] --> D[The pages<br/>are laid out] --> E[The site<br/>is up to date]
```

## Put it in a repository

1. Copy `kit/guide/workflow/.github/workflows/guide.yml`, pinned at a published version (a new repository gets it from `kit/new-repo.py --guide`).
2. The owner chooses, once, **Settings, Pages, Source: GitHub Actions**. Merged before that, the workflow stops with the address of that page: run it again afterwards.
3. Link the site at the top of the README.

There is nothing else to set. The name of the site is the title of the root `README.md`, its language the one the guide is written in, its version the one `CHANGELOG.md` opens on, its menu the links of `guide/README.md`, in their order and under their headings.

## What it refuses

The common check of every pull request (`common-check.yml`) already refuses, with the page and the reason:

- a link that leads nowhere, and a picture taken from another site;
- a word written between `<` and `>` outside of code: a browser takes `<name>` for a tag, and readers never see it;
- any HTML but the few tags GitHub shows as well (`details`, `br`, `picture`, `img`…);
- a symbolic link, which would publish a file from elsewhere.

The build reads each page again once laid out: it refuses a link that leads nowhere, and whatever could act or call another site, an SVG with a script included. Each page also carries a policy (`Content-Security-Policy`) that keeps the browser to the site's own files, diagrams included. It refuses too a repository where another workflow already publishes a site: the two would erase each other in turn. Such a repository keeps its own.

Only pages and pictures are published. Any other file of `guide/` stays on GitHub, where links to it lead.

## What it changes for the site

A link that leaves the guide goes to GitHub; a picture kept elsewhere in the repository comes along. The line of links back to the home page, useful on GitHub, goes away: the site has its menu. A page asks nothing of another site: the font and the library that draws diagrams come with it.

## Try it

```sh
bash site/install.sh /tmp/site-venv
python3 site/build.py --target <repository> --repo <owner>/<name> --out /tmp/pages --zensical /tmp/site-venv/bin/zensical
python3 -m http.server -d /tmp/pages
```

`python3 site/build.py --check --target <repository>` reads the links alone and needs nothing installed. The tests: `ZENSICAL=/tmp/site-venv/bin/zensical python3 -m unittest discover -s site/tests`.

## How it is made

[Zensical](https://zensical.org), pinned by hash with its packages (`requirements.txt`), builds the pages; `build.py` prepares them and writes its configuration; `theme/site.css` holds the colours. `guide-site.yml` runs it in two jobs: the first reads the repository, without any right to write; the second publishes, and reads nothing.
