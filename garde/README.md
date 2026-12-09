# garde

The organization's guard: a required workflow (`.github/workflows/garde.yml`) that an organization ruleset runs on every pull request from `main` of this repository. It reads the pull request as data, runs none of its code, and gives it a level.

| Level | When | What it takes to merge |
|---|---|---|
| ordinary | no workflow capability, rights, guard file or agent instruction touched | the job `garde` green |
| judged | a job that holds rights changes (a bump of a pinned action alone, by Renovate, stays ordinary: a commit given by anyone else may come from a fork), a file such a job runs changes, the check chain changes, a composite action or reusable workflow changes, agent instructions or settings change, a lockfile the guard cannot check appears, a Renovate ignore list grows, a tool pin of the guard moves (same names, new versions and hashes) | also the job `juge`: three reviews by the Claude API, all PASS |
| sensitive | a new capability (write permission, no permissions at all (the repository's default token), `id-token`, secret, `secrets: inherit`, environment, computed `runs-on`, a runner other than a GitHub-hosted label), a risky trigger (`pull_request_target`, `workflow_run`...), a judged change too large for the judge (over 150,000 characters), or, in this repository, the guard's own files | also the job `verrou`: a comment `Owner-approval: <head sha>` by a listed approver, written after the owner's word |

## Jobs

Each job first checks that it runs from `bowler-hats/.github/.github/workflows/garde.yml@refs/heads/main` (`GITHUB_WORKFLOW_REF`), then checks out this repository at the commit that started it (`GITHUB_WORKFLOW_SHA`), so the script, configurations and exceptions always come from `main`, never from the pull request.

- `garde` (`contents: read`): tools and rules below; exit 1 on any block.
- `juge` (`contents: read`, `pull-requests: read`, `id-token: write`): judged and sensitive pull requests, once ready for review (a draft fails with "judgment pending"; rerun the job after marking it ready). Token by workload identity federation, no stored key. The pull request's files reach it between delimiters it cannot guess. An outage (no answer, timeout, server error, rate limit) fails a sensitive change and a change to a job that holds rights, to the check chain, to agent settings or to a file they run, otherwise it warns; any other failure (a refused request, missing organization variables) fails.
- `verrou` (`contents: read`, `pull-requests: read`, `issues: read`): sensitive pull requests only. The comment must be a line of its own, name the current head commit, and come from an account listed in `approvers.json` (read from `main`, since anyone can comment a public repository) that is also an organization owner or member and a user, not a bot; a new push needs a new comment.

A job of a required workflow is rerun through the REST API, `gh api -X POST repos/<owner>/<repo>/actions/jobs/<job id>/rerun` (`gh run rerun` answers 404 on a ruleset run): `juge` after the pull request is marked ready, `verrou` after the approval comment.

## Controls

| Id | Control |
|---|---|
| G1 | gitleaks on the whole history of the pull request, with the default rules of the pinned version but none of its path allowlist (`config/gitleaks.toml`, regenerated on each bump), `gitleaks:allow` comments ignored, no `.gitleaksignore` of the pull request (it scans a bare copy, because gitleaks reads that file at the root of a checkout even with `--gitleaks-ignore-path`). Commit messages are not scanned |
| G2 | actionlint with the guard's configuration; a workflow that is not valid YAML |
| G3 | zizmor offline, ignore comments and the pull request's configuration not honoured, every input collected (a `.gitignore` does not hide a workflow), unreadable input fails |
| G5 | a job that holds rights (anything in the sensitive list but the runner choice) checks out the pull request (no repository, an expression, or its own name) and starts code of the repository (local action, script by path, interpreter given a file, package scripts, build, an action input that loads a local file) that the base did not start. When the base already started it, or an exception covers the job, a change of the files it starts is judged: files its steps run (given to a shell or an interpreter, or run by path, whatever their name), code files they name with or without extension, code files of the folders they work in or run (`cd`, `pushd`, `make -C`, `npm --prefix`, `unittest -s`, `python -m` with its packages' `__init__.py`, `node <folder>`, a working directory), from their working directory or the workspace, `package.json` and the files its scripts name, the `Makefile`, the local action's folder |
| G6 | the `check` job and every job it needs, transitively: removed, made conditional (job, or a step of the check job; skipping drafts only is allowed when its workflow listens to `ready_for_review`), allowed to fail (job or step), given a `shell` or `defaults` (job, step, or the check workflow's defaults), a `BASH_ENV` (in its env or written to `GITHUB_ENV`), a matrix computed by an expression, `always()` or `!cancelled()` on a job with needs whose steps do not read their results, given a new need that can be skipped, or its workflow given a `paths`, `paths-ignore`, `branches` or `branches-ignore` filter; a new job named `check` beside the existing one. Any other change to a job of that chain (a pin bump aside), a check job that loses a need or moves to another file, a job name computed by an expression, are judged |
| G7 | weakenings, unless a dated exception: Renovate, comparing the file Renovate reads first in the base and in the head (a file read first and added without delay replaces the configuration): `minimumReleaseAge` or its former name `stabilityDays` lowered or removed at the top level, a rule with a delay under the floor (the base's top delay, or 3 days when the base extends the organization's preset; `vulnerabilityAlerts` left out), a top delay under 3 days or the preset removed when the base extends it, `internalChecksFilter` other than `strict`, configuration removed or unreadable; `.npmrc`, at the root or in a sub-folder, `min-release-age` lowered, `ignore-scripts`, `allow-git` or `allow-remote` relaxed; agent settings (`.claude/settings.json`, `.claude/settings.local.json`), against the base or, for a new file, against nothing: losing a deny or ask rule, a hook (the whole hook: command, timeout, async...) or the bypass lock, setting `bypassPermissions` or `disableAllHooks`; a `<!-- garde -->` block that differs from `garde/claude-block.md`, once that file exists (until then, a change of the block is judged) |
| G10 | entries added or changed in a lockfile (`package-lock.json` and `npm-shrinkwrap.json` v2 or later, `Cargo.lock`, `requirements*.txt` with hashes; copies under `dev/recherche/` left out): known malware (`MAL-` in OSV); for npm, an invalid name or an entry without a version, an archive other than the entry's own on the registry, a version unknown to the registry or published less than 3 days ago, a package created less than 30 days ago that is new to the lockfile; an unreadable or older lockfile blocks. An outage (no answer, timeout, server error) only warns |
| G11 | in this repository, the proposed `garde.yml` against its canonical form, kept in the script of `main`: exact triggers, workflow permissions and env, three jobs with their permissions and GitHub-hosted runners, five steps each (source check, own checkout at the starting commit, target checkout, then exact commands), no `if`, `continue-on-error`, `defaults`, `shell` or similar key anywhere; and the markers of the proposed script, read as code |

Also judged: agent instructions (`CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` anywhere, files under `.claude/rules/`, `.claude/agents/`, `.claude/commands/`, `.claude/skills/`, `.claude/output-styles/`, and the files they import with `@path`) changed or removed, `.mcp.json`, any change of agent settings, a file that the agent's settings or MCP servers run (hooks, status line, helpers, servers; named with or without extension, or the main file of a folder they name), a file of a plugin kept in the repository (a folder holding `.claude-plugin/`, or a local `source` of a marketplace), a Renovate `extends`, `ignoreDeps` or `ignorePresets` that grows, a Renovate configuration read from another file, `minimumReleaseAgeBehaviour` other than `timestamp-required`, a change of the env, defaults or permissions of a workflow that has a job holding rights, a change of the runner of a job whose runner is computed, a lockfile the guard reads that is removed, a lockfile of another format added (`yarn.lock`, `pnpm-lock.yaml`...), a `Cargo.lock` source outside the registry.

Changing the canonical form of `garde.yml` takes a pull request of the script first, since G11 runs with the script of `main`. The G11 check of the script is a tripwire for an accidental loss, not a barrier: any change to the guard's files is sensitive, so it needs the owner's word and the judge.

## Exceptions

`exceptions.json`, read from `main`, by repository id. G10 exceptions name a `package` as `name@version` and only dated ones count. `structural`: no end (a gitleaks false positive by fingerprint, a job whose purpose needs it). `dated`: `since` and `until`, 30 days at most, ignored outside that window. A change of this file is sensitive and merges before the pull request that needs it.

## Organization variables (owner)

`GARDE_FEDERATION_RULE_ID`, `GARDE_ORGANIZATION_ID`, `GARDE_SERVICE_ACCOUNT_ID`, optional `GARDE_WORKSPACE_ID` and `GARDE_JUDGE_MODEL` (default `claude-opus-5-5`). Without them the judge fails.

## Run it locally

```
bash garde/install-tools.sh /tmp/garde-tools
GARDE_TOOLS=/tmp/garde-tools /tmp/garde-tools/venv/bin/python -m unittest discover -s garde/tests -v
/tmp/garde-tools/venv/bin/python garde/garde.py analyse --target <clone> --garde . --base <base sha> [--tools /tmp/garde-tools]
```

`cases/` holds the public attack cases: each file is a change a pull request could bring (from the files of `cases/_base.yml`, or this repository's own guard files when `own: true`), with the level and blocks it must get. Add a case with every new rule.

## Limits and not yet

- Online zizmor audits (they need a token) and a check of the actions' pinned commits against their tags.
- A sensitive pull request cannot pass a merge queue: the approval names the pull request's head, the queue checks its own commit. Merge it without the queue.
- The judge reads the diff and the whole changed workflows as written, not a normalized form.
- G11 accepts any commit for the pinned `actions/checkout` and any `ubuntu-*` label (checked against its tag: with the online audits above).
- A file started by a job that holds rights is found from what its steps and package scripts name: a script it calls in turn is not followed.
- That search is a heuristic: a code file under a folder a job works in is judged even when the job only uploads it, and a launch it does not read leaves the change ordinary. The lasting barrier is to keep the steps of jobs that hold rights free of repository code.
- A step that only names `needs.<job>.result` (in an `echo`, say) counts as reading the results: `always()` added beside it is judged, not blocked (`cases/g6-always-needs-only-mentioned.yml`).
- Once a Renovate redirection (`overridePackageName` and the like) has merged, itself judged, the bumps Renovate then proposes stay ordinary (`cases/limit-renovate-repin-after-redirect.yml`); the online check of pinned commits above closes it.
- In a merge queue the author is unknown: a Renovate bump that was ordinary on its pull request is judged there.
- G10 queries the OSV API directly rather than running OSV-Scanner: one less binary to pin; the `MAL-` records it reads are the same.
- `GITHUB_WORKFLOW_REF` and `GITHUB_WORKFLOW_SHA` stand for `job.workflow_ref` and `job.workflow_sha`, which actionlint does not know yet; they are equal outside a reusable workflow, which a required workflow is not. The first run on a test repository confirms it.
