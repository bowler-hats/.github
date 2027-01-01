# Starter kit

What every new repository of the organization starts with. In a clone of this repository, tags included, one command puts it in a folder, a clone of the new repository or an existing project:

```
kit/new-repo.py private|public <folder> --name <repository> --summary "<one line>" [--image] [--guide] [public only: --speaks english|french --license MIT|none|other]
kit/new-repo.py companion <folder> --name <public product> --product-version vX.Y.Z [--summary "<one line>"]
kit/new-repo.py --check private|public|companion <folder>
```

It takes the files of the last published version: `template/`, then over it at most one folder (private without an image: `private/`; private with an image: `image/private/`; public with an image: `image/public/`; public without an image: nothing), then `french/` when its users speak French (every private repository, and a public one with `--speaks french`), without `dev/` nor `passation.conf` for a public product ("Public product" below). `--guide` adds the first page of the user guide ("README and user guide" below). It chooses the form of `CLAUDE.md`, pins the shared workflows, fills what a machine knows, replaces no file already there (but the one-line README of GitHub's form), and names what is left to write or to merge (exit 3, 0 once nothing is). A repository nothing comes out of then loses its versions ("Without versions" below). The organization's control later reports a kit file that is missing or that differs, and a session puts it back.

Before it, the owner opens the prefilled form `https://github.com/new?owner=bowler-hats&name=<repository>&visibility=public|private&description=<one+line>`, adds a README (so that the default branch exists and the rest arrives by pull request) and creates the repository: a cloud session is refused the creation (tried on 2026-12-31).

Two settings live in each repository, because no organization default was found for them: `kit/repo-settings.json`, the one list, which the organization's control compares every repository to. Head branches are deleted after the merge, since a session may not delete one; GitHub's auto-merge, off by default, stays off, because a merge armed in advance would skip the last checks of `tools/pret.sh`. The first is one box to tick in the repository's settings (**Automatically delete head branches**), whenever convenient; `kit/repo-settings.sh <repository>` sets and reads back both with the owner's `gh`. The rest is held elsewhere: squash alone by the organization's ruleset on the default branch, the title and the body of the commit by `tools/pret.sh`, which gives them at the merge. A merge made without it (by hand on GitHub, or in a companion, which has no `tools/pret.sh` and whose `CLAUDE.md` asks the session to pass them) loses the pull request's body when they are forgotten, and nothing reports it. A repository is set up once the files below are in place and the control, run after them, reports for it no gap in its settings, access and kit files, and nothing it could not read.

| File | Role |
|---|---|
| `README.md` | one short page for who discovers, installs or develops; [what it holds](#readme-and-user-guide) |
| `CLAUDE.md` | session instructions, with the shared `<!-- garde -->` block copied word for word (the guard blocks a block that differs); its line `Language case:` says, in a public repository, which language form `tools/pret.sh` checks |
| `CHANGELOG.md`, `.changie.yaml`, `.changes/` | versions `X.Y.Z` computed by [changie](https://changie.dev) from one fragment per pull request; `## vX.Y.Z (YYYY-MM-DD)`, two sentences, newest first |
| `tools/changie.sh` | runs changie at a pinned version (downloaded once, checked against its published SHA-256); sessions call it non-interactively: `tools/changie.sh new --kind Fix --body "..."` |
| `tools/pret.sh`, `tools/pret.conf` | delivers in one command, `tools/pret.sh --open "<title>" <body file>`: the text is checked before anything is published, the pull request is opened ready with its version, so the checks run once; without `--open`, takes up a pull request already open. One ready pull request at a time: on a Renovate pull request, stops while `renovate/stability-days` is not green on Renovate's own commit; brings the branch up to date, writes the version in the pull request, marks it ready, reruns the guard's judge, waits for the checks and squash-merges at the tested head; before marking it ready and again before the merge, it checks the `Registre:` block of the pull request's body (one `- <ID> : closed | opened | unchanged` line per backlog line or lot, the grammar `passation.sh` reads, French verdicts too; ids made of letters, digits, `.`, `_` and `-`; a detail after the verdict only in a private repository, ids only in a public one or one whose visibility cannot be read; required when a delivered path changes; `Registre: none`, or `aucun`, `aucune`, `rien`, for a pull request that delivers nothing and touches no line), that a pull request which changes more than notes names in its `Relecture:` block the reader who had a fresh context, and that the title, and in an international public repository the body, are not plainly in the other language, and after the merge it names the closed lines that live in another repository's backlog, for `passation.sh --fermer` there; in a public repository, it refuses a final title or body that holds an entry of the owner's private-names list (read from a sibling clone); there too, unless `CLAUDE.md` holds the line `Language case: francophone` or a bot opened the pull request, it refuses a body without its four English lines (`What:`, `Why:`, `Unchanged:`, `Risk:`) and its section `## Détail (français)`, before it touches the branch and again before the merge; when it stops on the guard's `juge` (`verrou` in the three-job form; a sensitive pull request, exit 3), it posts once on the pull request a comment with the approval link at its head (`page` of `garde/approvers.json` in `PRET_GARDE`, default `bowler-hats/.github`; no approval line in it, not posted again while a comment holds that exact link); `pret.conf` lists the paths that never take a version and the checks that must be there; where files of the repository show a version, its optional `WRITE_NUMBERS` names the command of that repository that writes the coming number in them, committed as "Numbers vX.Y.Z" before the release commit and redone with it when the base moves (without it, that step does not exist); exit codes in the script's header |
| `.github/workflows/check.yml` | the `check` the rulesets require: the organization's common check, its version check, this repository's own tests; [what each one does](#the-check) |
| `.github/workflows/release.yml` | after a merge: tags the version and publishes its immutable GitHub release (`version.yml`); a repository that publishes an image extends it (`release/README.md` of this repository) |
| `private/` (beside `template/`) | a private repository copies it over `template/`: the same `check.yml`, its jobs sent to the organization's self-hosted runner, and to GitHub's when it is offline (so does the final `check` once a job before it failed; the runner choice, short, stays on GitHub's, like `release.yml`, which writes in the repository). It passes the organization's secret `RUNNER_STATUS_TOKEN`; without it, everything runs on GitHub's, with a warning. Nothing to set per repository: the secret and the runner group are set once, for all the private repositories of the organization |
| `image/public/`, `image/private/` (beside `template/`) | a repository that publishes a container image copies one of them over `template/`: its `check.yml` builds and scans the image on each pull request, its `release.yml` publishes it, attaches the compose pinned by digest and delivers it, its `scan.yml` scans the published image every week. `private/` sends the image to the organization's machine that has Docker and the rest to its self-hosted runner (the runner choices, the release, the delivery and the weekly scan, short, stay on GitHub's), GitHub's runners when they are offline; it passes the organization's secret `RUNNER_STATUS_TOKEN`, like `private/`. `public/` always runs on GitHub's |
| `.npmrc` | npm waits 3 days for a new version, runs no install script, takes nothing from git or a URL; kept even without npm today |
| `.claude/settings.json` | the agent may not read `.env` files nor force-push in a local session: a convenience, which some forms of a push get around. The rulesets forbid force pushes to the default branch; nothing holds these two rules in a cloud thread, which does not apply a repository's settings |
| `renovate.json` | extends the organization's preset (`renovate-config.json` of this repository); a repository adds only what is its own (merge hours, exceptions) |
| `passation.conf`, `dev/` | handover notes (in French, one English line on top) and their checks; private repository only (a public product keeps them in its companion, below) |
| `.gitignore` | `.env` files and the handover tools installed per session |

## The check

`.github/workflows/check.yml` calls two workflows of this repository, at a pinned commit whose version tag stands in a comment, for Renovate:

- the common check (`common-check.yml`): gitleaks, actionlint, zizmor, pages that stay readable, links of the guide;
- the version check (`version-check.yml`): the version the pull request carries, computed by changie.

It runs this repository's own checks too, and fails unless every job it needs passed. A repository that displays something (a page, a dashboard) adds the before/after job (`before-after/README.md` of this repository), out of what `check` needs.

## README and user guide

The README presents, on one short page:

- what it is: the sentence in bold under the title, word for word the repository's GitHub description (who changes one says so for the other);
- why it exists, what it does, the ways to install it, what would surprise, how it is made;
- one line to the releases, without a number, and the organization's security policy and contribution note, which live once, in this repository.

The guide tells how to do each thing, to who comes back three months later. A repository one uses has one from the start, in the language of its users: `new-repo.py --guide` puts its first page in `guide/README.md`; move the folder inside what gets installed when something is (a skill, a package), and link it from the README. A small tool needs only that page; add a copy of `page.md` (`kit/guide/english/` or `kit/guide/french/`), renamed after its goal, for each goal that outgrows it. A repository with nothing to use has none.

- One page, one goal: from 200 to 800 words most of the time, never a page made of one paragraph or of links alone. The first page leads to every answer in one click.
- A picture when it shows where to look or what one gets, never to decorate; what matters in it is also in the text. A picture of a screen is taken by a script, on made-up data.
- The guide changes in the pull request that changes the product.

A public repository publishes its guide as a site, at its own address, `https://<owner>.github.io/<repository>/`. The pages of `guide/` stay the only source, read on GitHub as on the site.

- `--guide` adds the workflow that does it (`guide/workflow/`) and the link under the first sentence of the README.
- The owner does two things, once: signing the first pull request, which a new repository needs anyway, and **Settings, Pages, Source: GitHub Actions**.
- A repository that already publishes a site keeps it: this workflow refuses to run beside it.
- A private repository publishes none: a site of GitHub Pages is open to everyone.

## Without versions

A repository has versions when what it delivers is installed, opened, or called by another repository at a given version. Otherwise (notes, a control, a list) it has none: no changelog, no release, no number to wait for. Once the files are copied, before the first pull request: `python3 kit/without-versions.py <new repository>`. It takes out changie, `CHANGELOG.md`, `release.yml` and the version check, sets `NOT_DELIVERED='.'` and the texts of `README.md`, `CLAUDE.md` and the backlog; a public repository without versions has no companion; run again, it changes nothing. It refuses a repository that publishes an image or already published a version. One that starts delivering later copies these files back from the kit.

## Public product

A public repository keeps no notes: the maintainers' context and backlog would leak private names and the owner's ways of working. Each public product with versions has a private companion, `<product>-dev`, that holds them (maintainer's decision of 2026-12-18); the product never names it.

- The product: `kit/new-repo.py public`. Its pull requests still carry the `Registre:` block, ids only; `tools/pret.sh` checks it and names, after the merge, the lines that live in another repository's backlog.
- The companion: create `<product>-dev`, private, with the same form once its name is in the owner's private-names list, then `kit/new-repo.py companion`, which puts there `companion/` and `template/dev/` (the context and the backlog open on `À jour de l'étiquette **vX.Y.Z** (JJ/MM/AAAA).`, the version the product's `CHANGELOG.md` opens: `passation.sh` fails on any other or none, so a brand-new product gets its companion once it has published a first version), and set `PREUVE_DEPUIS` and `FERMER_DEPUIS` when its notes arrive from an existing product in one commit. Its `passation.conf` names the product in `COMPAGNON_DE` (the version its context and backlog announce, the file map that covers both repositories) and in `PRODUITS` (`passation.sh --fermer` closes there the lines a product pull request closed). It has no CI and no version: the session merges its pull requests by squash.
- Moving an existing product: fill the companion with the product's `dev/` files first (diff them byte for byte), merge it, then remove `dev/` and `passation.conf` from the product in one pull request that names the migration line, and run `passation.sh --fermer` in the companion.

## Changie in a repository that already has versions

Do it in a pull request that delivers nothing. `.changes/vX.Y.Z.md`, named after the last published version, holds **every** version already in `CHANGELOG.md`, headings unchanged: `changie merge` rebuilds the file from `.changes/`, so whatever is missing there is lost at the next version. `CHANGELOG.md` still opens on that version. The version check refuses an adoption that also delivers, whether it raises the version or not.

No license by default: a public repository that targets users or contributors takes one, MIT unless decided otherwise, from `licenses/MIT` (`kit/new-repo.py` puts it with `--license MIT`).

`tests/` holds the tests of `pret.sh`, of `repo-settings.sh`, of `new-repo.py`, of `without-versions.py` and of the check pattern, run by the check of this repository: `python3 -m unittest discover -s kit/tests`.
