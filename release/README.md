# Versions, images and delivery

The organization's shared workflows for rule 7, which every repository calls at a commit of this repository pinned with its version tag in a comment (Renovate advances both), and the scripts they read from this repository at that same commit (`job.workflow_sha`), never from the calling repository. A change of any of them is sensitive for the guard (`SHARED` in `garde/garde.py`): it runs in every calling repository, with its rights.

One file per job, each with only its rights, but for `image.yml`, whose first job, without rights, builds what the second publishes and the third signs: a caller must grant every permission that any job of the workflow it calls asks for, a skipped one included, or the run does not start (a test holds every call of this repository, the kit and this README to it).

| Workflow | Rights it asks for | What it does |
|---|---|---|
| `.github/workflows/version-check.yml` | `contents: read` | on a pull request: the delivered paths it changes come with a `Release vX.Y.Z` commit written by `tools/pret.sh` (`changie batch auto`, `changie merge`) on the base branch as it is now (never the commit the event names, which can be an old one), holding nothing but `.changes/` and `CHANGELOG.md`, nothing delivered after it, changie's configuration and versions those of the base (the pull request adds fragments only), the number and the files changie writes again from the fragments before it, no fragment left, no link under `.changes/` nor as `CHANGELOG.md`, above the base's version (`version-check.sh`); on a merge queue or a push to the default branch, where a squash leaves no release commit, the last three only; started by hand or on a schedule, the same against the default branch as it is now (as a pull request on another branch, as a push, against its parent, on a commit the default branch already holds) |
| `.github/workflows/version-plan.yml` | `contents: read` | on a push to the default branch: the version `CHANGELOG.md` opens on, and whether it still has no tag (outputs `version`, `new`) |
| `.github/workflows/version.yml` | `contents: write` | on a push to the default branch: tags that version on the pushed commit and publishes its GitHub release from `.changes/vX.Y.Z.md` (read from the commit, a regular file only), with the files of the artifact `assets` (its identifier, or its name) attached before it is published (an immutable release takes no file afterwards) once gitleaks found nothing in them; warns when the release is not immutable (the organization's setting); nothing when the tag exists (`version-release.sh`) |
| `.github/workflows/image-build.yml` | `contents: read` | on a pull request: builds the image for every platform and runs Trivy on each (`platforms.sh`), on the runner of its input `runner` in a private repository, always on GitHub's in a public one; in the three image workflows, the build context, the Dockerfile and the Trivy policy stay inside the repository's checkout (`paths.sh`: relative, no `..`, no link that leads out) |
| `.github/workflows/image.yml` | `contents: read`, `packages: write`, `id-token: write`, `attestations: write` | on a push to the default branch, for a new version, in three jobs: `build`, which only reads, builds every platform once and runs Trivy on each (`platforms.sh`); `publish`, which writes the packages and checks out nothing of the calling repository, pushes that same image, digest unchanged (`push-layout.sh`), as `ghcr.io/<owner>/<image>:X.Y.Z` with its SBOM and its provenance (mode max), never overwrites a published version, then gives that digest the moving tags `latest`, `X` and `X.Y`, each only when the version is the highest of its scope on GHCR, never `0` for 0.x (`moving_tags.py`), with no second build and each tag read back; `attest`, in a public repository only, signs the provenance of that digest (GitHub has no attestation for a private one below Enterprise Cloud; the caller grants the same rights either way). In a private repository, `build` and `publish` run on the runner of the input `runner`; in a public one, every job stays on GitHub's (outputs `digest`, `ref`; a compose stays pinned by digest) |
| `.github/workflows/image-scan.yml` | `contents: read`, `packages: read` | every week (the caller's schedule): Trivy on the image of the latest release, or on its `latest` tag (`latest: true`) when the releases do not all rebuild it |
| `.github/workflows/deliver.yml` | `contents: write`, `checks: write` | on a push to the default branch: writes the compose (every image pinned by digest) and a `.env.example` made from its `env.example` (every recommended value active, the stack's Additional env file in Dockhand, never a file named `.env`; a name that looks like a secret, in English or in French, must stay empty, unless its value is a switch: true/false, yes/no, on/off, exactly 0 or 1), with the seccomp profiles the compose names, on the branch Dockhand follows (`deploy`, never the default branch), fast-forward only, after gitleaks found nothing in them (`deliver.sh`, `dotenv.py`; the compose is read as YAML, `compose_images.py`: every service an image pinned by digest, no `build`, `include` or `extends` of a file; `seccomp_profiles.py`: a profile named `seccomp=./name.json` in a service's `security_opt` is taken next to the compose in the artifact and delivered as `name-<digest>.json`, the compose changed to name it, since Compose does not recreate a container when only the file's content changes; a missing file, a link, a folder, a variable, or a file that is not a profile is refused, and any other file of the artifact is named in the log and not delivered); nothing when the branch already holds them, and never an older version over a newer one; the commit gets the check `delivered` before the branch moves to it (see below) |
| `.github/workflows/promote.yml` | `contents: write` | for a repository whose machines or scripts pull a branch: on a push to the default branch, after the caller's checks (the calling job `needs` them all), moves the branch `prod` to the pushed commit, forward only; nothing when `prod` already holds it, a failure when the two have diverged or `prod` does not exist; no input, no script of its own |
| `.github/workflows/guide-site.yml` | `contents: read`, `pages: write`, `id-token: write` | in a public repository, after a merge that changes its guide: builds the site of `guide/`, then publishes it at the repository's own address (`site/README.md`) |
| `.github/workflows/runner-choice.yml` | none (one secret, `RUNNER_STATUS_TOKEN`, passed by the caller) | in a private repository, before its other jobs: the self-hosted runner (input `runner`, `["self-hosted", "docker"]` by default) when one of the organization's runners that holds every label of that input (case ignored, as GitHub matches them) is online, GitHub's (input `fallback`) otherwise, as JSON in its output `runner`; an empty list is read four times over 45 seconds before falling back, since a runner re-registers for a few seconds after each job; an unreadable list, an absent token or the variable `RUNNER_DOCKER=no` (of the organization or of the calling repository) falls back at once, as does a calling repository that the event does not say is private; no read starts past 150 seconds, inside the job's three minutes |

Trivy runs from its image pinned by version and digest (`TRIVY_IMAGE`, the same in the three image workflows), each image mounted read-only (`trivy.sh`): it fails on a critical vulnerability that has a fix and lists the high and critical ones; a repository may leave out findings that cannot concern it with a Rego policy (`trivy-ignore`). The Trivy actions are not used: their tags were rewritten in March 2026 ([GHSA-69fq-xp46-6x23](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)).

## Pages that stay readable

The common check also reads the pages written for people (`readable.py`). A block is dense past 80 words in a paragraph or a list item, or 40 in a table cell.

- **Refused**: a pull request whose pages gain more than 40 words past those limits, taken all together, or more than 10 with one more dense block. A page that was there before may not gain more than 40 either, even when another gets lighter. The message gives the page, the line and the number of words.
- **Accepted**: cutting a dense block, even in two that are still dense; moving one as it is; putting a page into another, or a new one in its place, when the whole is no denser; a correction of a few words; any change elsewhere.
- **Shown, never refused**: pages already dense, long pages without a picture, text files the check does not follow.
- **Scope**: every Markdown file git holds, but for agents' instructions, histories, licences, maintainers' notes, tests and the kit's models (`LEFT_OUT`). `guide/`, `docs/` and the root `README.md` are always followed.

To try it on committed work, `origin/main` up to date, from a clone of this repository: `python3 release/readable.py --target <repository> --base origin/main`.

The same check refuses a link of the guide that leads nowhere (`site/README.md`).

## Calls

Every repository (the starter kit has both files): its `check` calls `version-check.yml` (`contents: read`), and a `release` workflow on a push to the default branch calls `version.yml` (`contents: write`). The paths that never take a version are the single-quoted `NOT_DELIVERED` line of the repository's `tools/pret.conf` on the base of the pull request, read as data (the starter kit's when the base has none): a pull request that changes it takes effect after it merges. A pull request that changes a delivered path needs its release commit, which `tools/pret.sh` writes: Renovate's are no exception, so they do not merge by themselves; a session finishes them with `tools/pret.sh`. Changie's configuration (`.changie.yaml`) changes in a pull request that delivers nothing. `common-check.yml`, `version-check.yml` and `version-plan.yml` take an optional `runner` input, as JSON (`'"ubuntu-26.04"'` by default, or `'["self-hosted", "docker"]'`): a private repository passes the runner its own workflow picked, so that a run spends no GitHub minutes. `version.yml`, `deliver.yml` and `promote.yml` hold `contents: write`, which is enough to merge a pull request, and always run on GitHub's runner; the `runner` input of `version.yml` has no effect any more, a caller can drop it.

A private repository chooses its runner once per run (and once more per other kind of machine, below), and passes it to its jobs and to the shared workflows that take a `runner` input:

```yaml
jobs:
  runner:
    uses: bowler-hats/.github/.github/workflows/runner-choice.yml@<commit> # <version tag>
    secrets: {RUNNER_STATUS_TOKEN: '${{ secrets.RUNNER_STATUS_TOKEN }}'}
    permissions: {}
  common:
    needs: runner
    if: ${{ !cancelled() }}
    uses: bowler-hats/.github/.github/workflows/common-check.yml@<commit> # <version tag>
    with: {runner: "${{ needs.runner.result == 'success' && needs.runner.outputs.runner || '[\"self-hosted\", \"docker\"]' }}"}
    permissions: {contents: read}
  tests:
    needs: runner
    if: ${{ !cancelled() }}
    runs-on: ${{ fromJSON(needs.runner.result == 'success' && needs.runner.outputs.runner || '["self-hosted", "docker"]') }}
```

Without `if: ${{ !cancelled() }}` and the result read, a run whose runner choice could not start (no GitHub minutes, GitHub's runners down) skips every job that needs it, and its required check fails; with them, its jobs go to the self-hosted runner. Passing the secret is a new capability of the calling job: the guard classes a pull request that adds it as sensitive, but for the starter kit's exact call, without input, at a commit of this repository's `main` (GH-177).

Building and publishing an image needs Docker with buildx, `skopeo`, `jq`, `git` and Python, which the ordinary self-hosted runner does not have all: it goes to a machine of its own (`docker-vm`, one virtual machine per job, thrown away after it), asked for by a second call of the runner choice, made only when there is a version to publish. Its fallback is GitHub's, never the ordinary runner. `build` and `publish` each get a machine of their own, so the Dockerfile never runs beside the token that publishes; the host of that machine could read this token while `publish` runs: it reads the code, writes or deletes the packages that repository may write (tags and versions included), and cannot sign. Only a private repository goes there: a public one stays on GitHub's runners whatever it passes, and the organization's runner group, closed to public repositories, is the barrier that holds even when an old run is started again after a repository became public. When the choice itself could not start, the image is not built and nothing is published: run the failed jobs again.

```yaml
  builder:
    needs: plan
    if: needs.plan.outputs.new == 'true'
    uses: bowler-hats/.github/.github/workflows/runner-choice.yml@<commit> # <version tag>
    with: {runner: '"docker-vm"'}
    secrets: {RUNNER_STATUS_TOKEN: '${{ secrets.RUNNER_STATUS_TOKEN }}'}
    permissions: {}
  image:
    needs: [plan, builder]
    if: needs.plan.outputs.new == 'true'
    uses: bowler-hats/.github/.github/workflows/image.yml@<commit> # <version tag>
    with:
      image: <name>
      version: ${{ needs.plan.outputs.version }}
      runner: ${{ needs.builder.outputs.runner }}
    permissions: {contents: read, packages: write, id-token: write, attestations: write}
```

The choice is made once per run: running the failed jobs again keeps it, even with `RUNNER_DOCKER=no` set since. A machine that stops after it was chosen leaves the build in the queue: start it again and the run goes on. After 24 hours, GitHub cancels the job that waits: run the failed jobs again; the image to publish is kept three days from its build, waiting included, and later the whole run starts again. If the machine cannot start, cancel the run, set `RUNNER_DOCKER=no` and run every job again; release a new version only when the image of that one is already published (a published version is never overwritten).

`kit/private/` holds the check of a private repository that publishes no image, with this choice. `kit/image/` holds the workflows (check, release, weekly scan) of a repository that publishes an image, ready to copy: `private/` with this choice, `public/` without it. In a private repository, the jobs that come after `image` test the result they need (`if: ${{ !cancelled() && needs.image.result == 'success' }}`): `image.yml` skips its job `attest` there, and a skip can travel down a chain of `needs`.

A repository that publishes an image, on a push to the default branch, in this order:

```yaml
jobs:
  plan:
    uses: bowler-hats/.github/.github/workflows/version-plan.yml@<commit> # <version tag>
    permissions: {contents: read}
  image:
    needs: plan
    if: needs.plan.outputs.new == 'true'
    uses: bowler-hats/.github/.github/workflows/image.yml@<commit> # <version tag>
    with: {image: <name>, version: '${{ needs.plan.outputs.version }}'}
    permissions: {contents: read, packages: write, id-token: write, attestations: write}
  render:   # the repository's own job: the compose pinned by digest (needs.image.outputs.ref), uploaded as an artifact, whose identifier is its output `files` (`artifact-id` of the upload)
  release:
    needs: [plan, render]
    uses: bowler-hats/.github/.github/workflows/version.yml@<commit> # <version tag>
    with: {assets: "${{ needs.render.outputs.files || 'missing' }}"}
    permissions: {contents: write}
  deliver:
    needs: [plan, render, release]
    uses: bowler-hats/.github/.github/workflows/deliver.yml@<commit> # <version tag>
    with: {version: '${{ needs.plan.outputs.version }}', files: '${{ needs.render.outputs.files }}'}
    permissions: {contents: write, checks: write}
```

A pull request builds it with `image-build.yml` (`contents: read`); a weekly schedule scans it:

```yaml
on:
  schedule: [{cron: '17 4 * * 1'}]
permissions: {}
jobs:
  scan:
    uses: bowler-hats/.github/.github/workflows/image-scan.yml@<commit> # <version tag>
    with: {image: <name>}
    permissions: {contents: read, packages: read}
```

A repository delivered by a branch moves it at the end of its own checks:

```yaml
jobs:
  delivered:
    name: ${{ github.event_name == 'push' && github.ref == 'refs/heads/main' && 'delivered' || 'not a delivery' }}
    needs: check   # the job that sums up every check of the run
    if: ${{ always() && github.event_name == 'push' && github.ref == 'refs/heads/main' }}
    runs-on: ubuntu-slim
    timeout-minutes: 2
    permissions: {}
    steps:
      - env: {CHECK: '${{ needs.check.result }}'}
        run: test "$CHECK" = success
  promote:
    needs: [check, delivered]
    if: ${{ !cancelled() && needs.check.result == 'success' && needs.delivered.result == 'success' && github.event_name == 'push' && github.ref == 'refs/heads/main' }}
    uses: bowler-hats/.github/.github/workflows/promote.yml@<commit> # <version tag>
    permissions: {contents: write}
```

With `always()` or `!cancelled()`, the caller reads the result of its checks itself, as here: `promote.yml` cannot see it, and would deliver a red commit. Without the condition on the event, it fails on every pull request. The branch `prod` is created once, by hand, on a commit of `main` that already carries the check `delivered` when a ruleset requires it.

A branch that machines install from (`deploy`, `deploy-*`, `prod`) can be closed to direct pushes by a ruleset that requires the check `delivered` **from GitHub Actions** (integration 15368), without any bypass: GitHub refuses GitHub Actions itself as a bypass actor, but a check from GitHub Actions is written by a workflow, not by an account that pushes. The rule closes direct pushes; it does not replace the review of the workflows. `deliver.yml` writes it on the commit it is about to put on the branch, hence `checks: write`; `prod` moves to a commit of `main`, which carries it as the check of a job of that name, hence no permission. That job fails rather than being skipped, since GitHub counts a skipped check as passed, and no job bears that name on a pull request.

Every platform of `platforms` (checked: lowercase names separated by commas; `linux/amd64` by default) is built, on a pull request as before publishing, under QEMU for a foreign one (`docker/setup-qemu-action`, its binfmt image pinned by version and digest, `BINFMT_IMAGE`) in a single build with its SBOM and its provenance, written as an OCI layout; Trivy scans each platform's image in that layout, and it is that layout which is published, byte for byte: the digest scanned is the digest on GHCR. Before publishing, the layout goes from one job to the other as an artifact of the run (`image-<image>`), whose content `publish` replaces with a few bytes when it is done (kept three days at most if it fails): in a private repository, artifacts count in the storage of the organization's plan, and a plan used up stops every upload. The machine that runs the Dockerfile thus never holds the token that publishes or signs, even if a build step escaped BuildKit's sandbox; the separation does not vouch for the content of the image, which that step could still change, nor for the verdict of the scan, given by that same machine, self-hosted or not. A version already on GHCR is refused by `publish`, so after the build: the job that builds has no right to read private packages. An emulated build is several times slower than a native one: the job keeps its 60 minutes. In a public repository, the image is pushed, and takes its moving tags, before its provenance is attested: when the attestation fails, `latest` names an image without signature until the failed job is run again, which signs the digest already on GHCR, and nothing is released or delivered meanwhile; if the whole run starts again (another build, another digest, refused by "never overwritten"), the way out is a new version (a `Fix` fragment), the version left without attestation is not delivered. Tests: `python3 -m unittest discover -s release/tests` with a Python that has PyYAML (the CI uses the guard's; the pinned changie of the starter kit; `GARDE_TOOLS` for a real gitleaks).
