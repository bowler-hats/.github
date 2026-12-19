# Starter kit

What every new repository of the organization starts with. A session copies `template/` to the root of the new repository (hidden files included: `cp -a kit/template/. <new repository>/`), then fills the `<...>` placeholders. The organization's control later reports a kit file that is missing or that differs, and a session puts it back.

Right after the repository is created, from a session that holds the owner's `gh` (cloud sessions lack the admin right): `kit/repo-settings.sh <repository>`, or `kit/repo-settings.sh --create public|private <repository>` to create it as well. It sets what GitHub keeps per repository and the organization cannot default (head branches deleted after merge, squash only, squash commit titled by the pull request and carrying its body) and reads it back; exit 0 only when every repository matches. The organization's control reports a repository whose merge settings differ; the same command fixes them.

| File | Role |
|---|---|
| `README.md` | presentation; links the organization's security policy and contribution note, which live once, in this repository |
| `CLAUDE.md` | session instructions, with the shared `<!-- garde -->` block copied word for word (the guard blocks a block that differs) |
| `CHANGELOG.md`, `.changie.yaml`, `.changes/` | versions `X.Y.Z` computed by [changie](https://changie.dev) from one fragment per pull request; `## vX.Y.Z (YYYY-MM-DD)`, two sentences, newest first |
| `tools/changie.sh` | runs changie at a pinned version (downloaded once, checked against its published SHA-256); sessions call it non-interactively: `tools/changie.sh new --kind Fix --body "..."` |
| `tools/pret.sh`, `tools/pret.conf` | one ready pull request at a time: brings the branch up to date, writes the version in the pull request, marks it ready, reruns the guard's judge, waits for the checks and squash-merges at the tested head; before marking it ready and again before the merge, it checks the `Registre:` block of the pull request's body (one `- <ID> : closed | opened | unchanged` line per backlog line, ids only; required when a delivered path changes; `Registre: none` for a pull request that delivers nothing and touches no line), and after the merge it names the closed lines that live in another repository's backlog, for `passation.sh --fermer` there; in a public repository, it refuses a final title or body that holds an entry of the owner's private-names list (read from a sibling clone); when it stops on the guard's `verrou` (a sensitive pull request, exit 3), it posts once on the pull request a comment with the approval link at its head (`page` of `garde/approvers.json` in `PRET_GARDE`, default `bowler-hats/.github`; no approval line in it, not posted again while a comment holds that exact link); `pret.conf` lists the paths that never take a version and the checks that must be there; exit codes in the script's header |
| `.github/workflows/check.yml` | the `check` the rulesets require: calls the organization's common check (`.github/workflows/common-check.yml` of this repository: gitleaks, actionlint, zizmor) and its version check (`.github/workflows/version-check.yml`: the version the pull request carries, computed by changie) at a pinned commit (with its version tag in a comment, for Renovate), runs this repository's own checks, and fails unless every job it needs passed |
| `.github/workflows/release.yml` | after a merge: tags the version and publishes its immutable GitHub release (`version.yml`); a repository that publishes an image extends it (`release/README.md` of this repository) |
| `.npmrc` | npm waits 3 days for a new version, runs no install script, takes nothing from git or a URL; kept even without npm today |
| `.claude/settings.json` | the agent may not read `.env` files nor force-push (a convenience: the rulesets are what forbid force pushes to the default branch); applies to local sessions only (cloud project threads do not apply a repository's settings: the cloud environment and the `garde` plugin hold that role there) |
| `renovate.json` | extends the organization's preset (`renovate-config.json` of this repository); a repository adds only what is its own (merge hours, exceptions) |
| `passation.conf`, `dev/` | handover notes (in French, one English line on top) and their checks |
| `.gitignore` | `.env` files and the handover tools installed per session |

No license by default: a public repository that targets users or contributors takes one, MIT unless decided otherwise, from `licenses/MIT` (fill the year and the holder).

`tests/` holds the tests of `pret.sh`, of `repo-settings.sh` and of the check pattern, run by the check of this repository: `python3 -m unittest discover -s kit/tests`.
