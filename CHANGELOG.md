# Changelog

Newest version first. Each version: `## vX.Y.Z (YYYY-MM-DD)`, then two sentences.

## v1.17.0 (2027-01-01)
The starter kit says that the sentence in bold under a README's title is also the repository's GitHub description. One sentence, written once, instead of two that drift apart.
The common check refuses a pull request that makes the pages it changes denser: a paragraph past 80 words, a table cell past 40, or one already past that which swells. A page no longer turns into a wall of text one addition after another; cutting one, correcting a few words or changing anything else passes.
A change to the findings an analysis tool leaves out, or to the settings of Trivy or CodeQL, needs the owner's signature, and a change to how these tools run is judged. Removing a list stays ordinary: it only shows more.
A public repository publishes its user guide as a site, at its own address, with a menu, a search and dark colours: the shared workflow `guide-site.yml`, which `kit/new-repo.py --guide` puts in place. The pages of `guide/` stay the only source, and the common check refuses a link of the guide that leads nowhere.
The starter kit's delivery script turns a pull request back into a draft whenever it stops for anything but a wait, and lets the first of two made ready together go on. Two version fragments written in the same second no longer replace each other, and a private repository's check no longer waits for a self-hosted runner that is off when a job before it did not succeed.
In a Claude session, `rm` no longer starts a full analysis by the guard's hook, several seconds long, when nothing is pushed. The hook took the script that runs in place of `rm` there for a possible push.

## v1.16.0 (2026-12-31)
Starter kit: tools/pret.sh can write the coming version in the files of a repository that show one, through an optional command, WRITE_NUMBERS of tools/pret.conf, and writes it again when another pull request merges first. Without that setting, nothing changes.

## v1.15.1 (2026-12-31)
The garde:mecanique subagent starts without the user's and the project's CLAUDE.md files. Its brief is closed and must name the commands and the bans, so those files only added weight to every launch.
Guard: a job that already held a secret and hands it to another action, workflow, image or address is now sensitive, where the judge alone read it; the starter kit's exact call of the shared runner choice, in a private repository, is judged. The first pull request of a private repository without an image no longer waits for a signature.
Session hook: a script it cannot read yet, beside a command of the GitHub CLI that only reads, is no longer refused as a publication. A script that the same line writes or feeds with such a command still is.

## v1.15.0 (2026-12-31)
One command, `kit/new-repo.py`, puts the starter kit in a new repository or an existing project, private, public or companion, fills what a machine knows and names what is left to write. Before, a session copied and filled the files by hand from the README.
The starter kit gives a README that presents (what, why, ways to install, what would surprise), in English or in French, and the pages of a user guide. A repository one uses explains itself from the start, on short pages, to who comes back three months later.

## v1.14.0 (2026-12-31)
The settings asked of each repository shrink to two, merged branches deleted and auto-merge off: the ruleset holds the squash, `tools/pret.sh` the text of the commit. The owner creates a repository with a prefilled GitHub form, so `kit/repo-settings.sh` loses `--create`, and it no longer sets a renamed repository when given its old name.
The before/after comparison no longer reads what a closed `details` block holds. Chrome gave that hidden content the places of its last layout, so an unchanged page could be reported as moved.
The delivery to a deploy branch marks its commit with the check `delivered` before the branch moves to it, so that a ruleset can require it and refuse a direct push; an old run started again no longer puts an older version back. The job that calls deliver.yml now also grants `checks: write`: a repository that lacks it adds it before it takes this version, or its release run is refused.
The starter kit has a form for a repository that delivers nothing: one command takes out its changelog, its releases and its version check. The README of the others leads to their releases, so that a reader finds what changed.

## v1.13.0 (2026-12-31)
A stack delivered by `deliver.yml` can carry its own seccomp profile: the file its compose names (`seccomp=./name.json`) is delivered next to it under a name holding its digest, and anything else in the artifact stays out. The guard now asks for the owner's signature when such a profile is added or its content changes, when `security_opt` comes from a variable, and reads the stacks kept under `.github/`.
The plugin's hook lets a syntax check pass when it is alone on its line (bash -n on a script, with a cd or an echo), and a denial names the program and the script it could not follow. The hook read the checked script as if it ran, and its message called a push what may only be a text that names one.

## v1.12.0 (2026-12-31)
A shared workflow, promote.yml, moves the branch prod of a repository to the commit whose checks have just passed, forward only. It is meant to replace the copies that repositories delivered by a branch have each written.
The plugin's hook reads a script started by a shell that a variable names as it reads any other script, and refuses with an explanation when such a shell is handed a push it cannot read. The check before a push did not see these launches.
The guard reads the Docker stacks of a repository: a new secret, a secret given to one more service or a folder of the host is judged, and what gives a service the machine waits for the owner. What a stack gains is then read before it merges; deliver.yml also takes AUTHKEY and CERT_ID for names of secrets, whose example value must stay empty.

## v1.11.1 (2026-12-30)
The before/after comparison reads a drawing with an empty attribute instead of giving up on its screen, and now shows two changes that it missed, another text in a list of options and something empty that fills or empties, such as a bar at 0 % or a folded block. Its page also says that the server's font can make text wider or narrower than on a phone.
A new version of an action published by another than GitHub or this organization now waits 14 days, not 3, before Renovate merges it by itself. Nobody reads an action's code, so the delay is the only guard against a hijacked release.
The shared workflows version.yml and deliver.yml take the files of a release by the identifier of their artifact, and the kit's image workflows give it. A file that another job of the same run would put under the same name is no longer attached to a release nor delivered; a name still works.
The plugin refuses an npm, npx, pip, pipx or uv command that could install packages published less than three days ago, and says what to write instead. A line at session start only warned that an older npm ignores the delay; the script of the former sessions journal is gone too.

## v1.11.0 (2026-12-30)
A marketplace whose lines only move up to a version published by a public repository of the organization is now ordinary: the guard proves the tag, its commit and its place on that repository's main. Until now each such bump asked the owner's signature for code already reviewed in its own repository.
The shared Renovate preset now follows an image pinned in a workflow variable, and this repository's settings follow changie: Trivy and the QEMU emulator that every image build runs aged without a sign. The check runs Renovate's validator on the preset before each merge, since an error in it reaches every repository at once.
The guard's workflow says that the judge's model variable is optional, so the weekly control no longer reports it as missing. The guard's README lists what makes a change sensitive point by point instead of one long table cell.
The guard reads the steps of a group (parallel) like any other step, sends the judge whole a file that the instructions start to import, and rates the settings of the repositories, the starter kit and an editor's tasks. Its hook no longer takes comparing or copying the merge script for a push.
The plugin ships a second subagent, relecteur, for a review in a fresh context without web tools or connectors. What it reads can then no longer send it to a page or to an account.
The kit's tools/pret.sh delivers in one command: --open checks the title and the body, writes the version, pushes once and opens the pull request ready. The checks then run once, where a draft first cost a second run in nearly half of the pull requests.
The kit's tools/pret.sh refuses a change of more than notes whose body names no reader with a fresh context, and a title or a body plainly in the other language. Both were rules that nothing held.
A fragment goes with a delivered change and only with it: the version check and tools/pret.sh refuse a fragment in a pull request that delivers nothing, one without text, and a delivered change without its own. The kit's private companion is born with its Renovate configuration.
The plugin refuses a subagent on a Fable model, the most expensive one. It replaces a journal of how sessions start subagents, which nobody read and which a cloud session lost at its end.
The shared Renovate preset opens its weekly groups all day on Monday instead of before six in the morning. The hosted Renovate visits some repositories once a day only, and two of them missed that window.

## v1.10.0 (2026-12-30)
The shared Renovate preset now holds what repositories repeated: Paris time, npm 11, compiled Python requirements, Dockerfile and .env.example versions, a group for GitHub Actions and one for images. A moved short tag and a new Python or Rust minor no longer merge by themselves.
A shared workflow shows what a pull request changes on screen: the same screens before and after, whole, with the changed zones framed, in one page GitHub opens in the browser, without a model, a secret or a write permission. A repository calls it from its own check workflow with a settings file, on the machine that workflow already uses, and tools/pret.sh prints the link before it merges.
The instructions copied into every repository name the guard's two jobs, `garde` and `juge`, and say to rerun `juge` after the owner's signature, since `verrou` no longer exists. The notes repository of a public product is told that the guard is required there and how its pull requests merge.
The starter kit holds the check of a private repository that publishes no image (kit/private/): its jobs go to the organization's self-hosted runner, and to GitHub's when it is offline. Until now only a private repository with an image got it; the others spent GitHub minutes for every job.
The garde plugin now prints one line at session start when the machine's npm would ignore min-release-age (npm older than 11.10.0, or no positive delay). It stays silent otherwise and never blocks a session.
A second, spare key of the owner can sign a sensitive pull request (garde/approvers.json). Losing access to the first one no longer leaves every sensitive change stuck.

## v1.9.0 (2026-12-29)
When a pull request is larger than the judge's room, the judge reads the files a sensitive reason named first and tests last, and a file that does not fit is left out whole instead of cut. The files left out are named to the owner before signing.
The owner's signature of a sensitive pull request now holds for its head brought up to date with the base, when the guard finds the same change and nothing else. A conflict, an extra commit or a change of what the pull request runs still asks for a new signature.
The guard now holds what npm installs by the lockfile itself, each archive tied to the registry's integrity, and judges whatever could change what npm reads or runs on install, instead of trying to read every setting as npm will. An install script or node-gyp build a dependency brings is named for review.
Removing or rewriting an entry of private-names.txt now needs the owner's signature, and a change of etat-voulu.json is read by the judge. Both files, at the root of any repository, decide what a control catches.

## v1.8.0 (2026-12-29)
The settings GitHub keeps per repository are one data file, kit/repo-settings.json, that the kit sends and reads back, and that the organization's control will compare; GitHub's auto-merge joins it, off. Two hand-kept copies of the list had already drifted apart once.

## v1.7.1 (2026-12-29)
The guard checks that every action or shared workflow a pull request adds or moves is pinned to a published version of its repository, the one its comment names, and asks for the owner's signature otherwise. An action moved to another published version in a job that holds rights is judged, whoever opened the pull request.
The shared version check compares a pull request with its base branch as it is now, not with the commit the event names. That commit can stay where it was after the base is merged into the branch, and the check then refused, as the pull request's own, what others had merged since.
The shared delivery workflow no longer presents an image override as the way to roll back. It works only when the delivered compose still reads the variable; where the compose names its images by digest, setting it does nothing, and going back takes an earlier compose or a new version.
The shared runner choice serves private repositories. For any other calling repository, or when the event does not say, it answers with GitHub's runner at once, as the shared image workflows do.
The guard reads the result of its workflow check from its exit code, and holds an npm settings file to one plain form, a name and its value per line. An exclusion from the adoption delay, a fixed date, another settings file or another registry is refused.

## v1.7.0 (2026-12-29)
In a private repository, the shared image workflows can build and publish on a self-hosted machine that has Docker, given by their new input runner, so that an image spends no GitHub minutes; a public repository, and the job that signs, now apart from the one that publishes, always stay on GitHub's runners. The runner choice counts the runners that hold every label asked for, and the starter kit gains the workflows of a repository that publishes an image.
The guard's actionlint knows the label docker-vm, the organization's machine that builds container images, used alone. The guard still rates a job that runs there as a runner other than a GitHub-hosted one.
The guard's secret scan reads every file as text, so that a file git calls binary because it holds a NUL byte is scanned too. Such a file hid a secret from it.
The guard runs the judge and the owner's lock in one job, which still computes its own level with no third-party tool, so each pull request starts two jobs instead of three; a sensitive head the owner has signed is not sent to the judge again. The check run verrou no longer exists: a tool that waits for it by name must stop listing it.
Before it asks for the owner's signature or merges, tools/pret.sh checks that GitHub reports the guard's jobs on its own runners, and that they come from the guard the organization imposes, not from a workflow of the repository with the same path, and stops otherwise. The result of the guard thus never rests on a machine the organization runs; the repository's own checks may still use one.
The plugin's hook no longer takes for a push a plain sed that prints lines by number of a file whose name or text says push, such as the merge script. A session working ahead of the default branch could not read its own files; any other command that names a push, a Python program included, is still read as a push.
The shared version workflow, which writes the tag and the release, always runs on GitHub's runner, and its runner input has no effect any more; a private repository that passed its own machine is corrected once its pin moves to this version. That right is enough to merge a pull request, so the guard also asks for the owner's signature when a job that holds it moves to a runner GitHub does not host, private repositories included.

## v1.6.0 (2026-12-28)
The guard reads a runner passed to a reusable workflow through with: as a runs-on, counting any routing it cannot follow as computed, and recognises GitHub-hosted runners by GitHub's exact list of labels rather than a pattern. Some jobs move up a level (a self-hosted label such as ubuntu-custom, an old or larger runner); its checkout of itself may now take its whole history.
The shared version check now also runs when a repository's check is started by hand or on a schedule, against the default branch, or against the parent commit when the default branch already holds the commit. It refused those runs before, so its job always failed.
The guard and the common check run their own pinned shellcheck on workflow shell steps, where a runner without one skipped them in silence. Renovate follows the versions of the guard's three binary tools, and a change that only raises versions of its pins, with their hashes, is now judged, as documented, instead of asking for a signature each time.
The weekly image scan can read an image's latest tag instead of the version of the latest release (input latest). A repository whose releases do not all rebuild their image can now use it, since its latest release may have no image of its own.
A new shared workflow, runner-choice.yml, tells a private repository whether to run its jobs on its self-hosted runner or on GitHub's, from the runners online. It reads an empty list again for 45 seconds before falling back, since a runner re-registers for a few seconds after each job and the copies it replaces fell back on that.
The shared image workflow now builds and publishes in two jobs, so the machine that runs a repository's Dockerfile no longer holds the token that publishes and signs. The image is built once, scanned, then published as it is, so the digest scanned is the digest on the registry; callers change nothing but the pinned commit.
The shared version check refuses a head that shares no history with its base, and any comparison git cannot make. A file of the base that git cannot read fails too. These errors used to read as nothing delivered or no version, and could pass.
The guard judges, instead of rating sensitive, the starter kit's call of the shared version workflow with contents: write alone, in its exact form and pinned on a commit of this repository's main, as GitHub confirms. Any other form, a commit main does not hold or an answer that cannot be read keeps the call sensitive.
The judge gives one answer instead of three: of claude-sonnet-5-6 on a judged change, of claude-opus-5-6 on a sensitive one (GARDE_JUDGE_MODEL replaces it there only), and reads it only when the model ends its turn. By estimate, three answers on every run would exhaust its 30 dollars a month once the guard covers every repository; three caught no planted fault that one missed.
tools/pret.sh reruns the guard's judge only when it was not asked because the pull request was a draft, as its annotation says. It used to rerun one that had already passed on the same head, after a stop on a red check, and the guard then asked for the owner's signature.
Correction to the notes of v1.5.0, which say that the judge's opinion never fails its job, then that an objection waits for the owner's signature. Since v1.5.0, the opinion never fails the job on a sensitive pull request only; on a judged one, an objection or no verdict fails it until the owner signs.
The judge's verdict and reasons now also go to an annotation of its job, and tools/pret.sh prints them with the approval link when a pull request waits for the owner's signature. On a sensitive pull request that opinion serves the owner alone, and it stayed in the run's summary, unseen before signing.
tools/pret.sh no longer waits for a job named verrou, so that the guard can run its lock in the job juge; a repository whose pret.conf names verrou drops it first. A lock in a job of its own still stops the merge until the owner signs, and a workflow run that ended red stops it even when no red check is listed.
The guard accepts its workflow with two jobs, garde and juge, where juge runs the judge and the owner's lock with the rights of both, beside the three-job form and exactly; a job name is refused in both forms. The workflow can then move to two jobs, a third fewer runner starts a head, in a pull request of its own that brings the combined mode; without it, the change is blocked.
The guard no longer blocks a job of the check chain that runs whatever the organization's runner choice gave, on its fallback runner, as this repository's README shows it. The runner choice, pinned by commit and without needs of its own, tests nothing, so its failure hides none; any other need must still have its result read.

## v1.5.0 (2026-12-27)
A structural exception of the guard can now name one zizmor audit in one workflow file of one repository, which then warns instead of blocking. It covers the comparison repository's read-only app token, which the token action cannot scope without losing reads of variables and of some organization secrets.
The guard's secret scan (G1) now lets through a finding whose value is exactly one public chain identifier, decoded whole: an EVM address with a valid EIP-55 checksum, or a Stellar account or contract key with its version and CRC16. Public addresses no longer need an exception each, while seeds, private keys and any value that does not decode whole stay blocked.
The guard's plugin hook and the tool installation it starts now run Python isolated, and its analysis runs without the PYTHON variables. A planted PYTHONPATH or a module in the session's folder could otherwise make the hook let a push through without a word.
The guard's check-chain rule (G6) now allows a condition whose parts joined by && are each allowed alone, or that excludes only the schedule event, since such a condition cannot skip a pull request's check. A top-level ||, a variable or any other event stays blocked.
The guard's judge now gives an opinion that never fails its job: its three verdicts, their reasons and their cost in tokens go to the run's summary, with a warning when one answer would block or when it gives no opinion. The script's rules, the review and the owner's signature decide, as decided for the organization.
The guard's three jobs run on GitHub's single-CPU runner, ubuntu-slim, which costs a third as much per minute in a private repository, and the guard job's limit is 15 minutes, that runner's own. The guard needs nothing a container lacks; the README says how to go back to a full runner.
The plugin's secret scan before a push works in a shallow clone, the default of cloud sessions, where it refused every push with "gitleaks did not run". It now reads the pushed commits down to the clone's shallow boundary; any other scan still refuses a shallow clone and says to run git fetch --unshallow.
On a judged pull request, an objection or no verdict of the judge now waits for the owner's signed approval of the head, as a sensitive pull request does, and the judge passes once that line is on the pull request; an outage is asked again once, and an outage that lasts or a spent credit gives a warning only. The approval page lists these pull requests too, and tools/pret.sh stops on them with exit 3 as on the lock.

## v1.4.0 (2026-12-24)
The guard now rates a plugin kept in a repository by what it does. A plugin that runs or acts by itself (hooks, agents, servers, monitors, executables, settings, a hook in a frontmatter, a link) has every file sensitive, while every file of a plugin of skills, commands, output styles and themes is judged; its manifest, those parts and what they start are always sensitive.
The guard blocks a job added without timeout-minutes or whose limit is removed (G13), and the starter kit's check stops a run replaced by a newer push to the same pull request. A hung or outdated job held its runner until GitHub's six-hour default or the end of a useless run.
The plugin hook now runs gitleaks on the commits each push sends, merge resolutions included and without the local git configuration, installed once for Linux or macOS, so a secret is stopped before it reaches GitHub. A pushed tag that names a file rather than a commit is refused, since gitleaks reads commits only.
Check G6 now requires ready_for_review when any job of the check chain, or any of their steps, skips drafts, not only the check job. A draft skip elsewhere on the chain would otherwise let the required check pass untested once the pull request is ready.
What a repository declares that runs or acts by itself, outside a plugin, is now sensitive like an active plugin's parts: agent settings beyond permissions (hooks, status line, helpers, plugins, environment), MCP servers, subagents, hooks in a Markdown frontmatter, and the files they start. A change of the permissions or of plain instructions stays judged.
The guard's secret scan reads each commit from its own objects only, ignoring caches kept in the clone. A cache written in a clone could otherwise change what the scan reads before a push.

## v1.3.3 (2026-12-24)
The starter kit's pret.sh no longer merges a Renovate pull request before its release age is met once commits were added to its branch. It reads renovate/stability-days on Renovate's own commit, since the new head carries no such status.

## v1.3.2 (2026-12-24)
Renovate could leave the 3 day age check pending for good on a Docker image digest update, so the pull request never turned green. The shared preset now lets that check pass when Renovate knows the tag itself is more than 3 days old; a shortened node tag still waits.

## v1.3.1 (2026-12-23)
The shared Renovate preset now also updates the dependencies kept in test folders, which the preset it builds on skips. Each repository had to undo that by itself, and one that forgot let its test tools age without a word.

## v1.3.0 (2026-12-23)
In a public repository, pret.sh now refuses a pull request whose body lacks four English lines (What, Why, Unchanged, Risk) followed by a French detail section, so that anyone can read the change at a glance and the detail stays in the maintainer's language. A repository for a French-speaking public opts out with the line Language case: francophone in its CLAUDE.md, and private repositories and bots are not concerned.

## v1.2.0 (2026-12-23)
The starter kit gains a private companion for public products: kit/companion/ holds the notes repository's instructions and handover settings, and the template's CLAUDE.md has a public variant without dev/. A public repository no longer starts with notes that could leak private names.

## v1.1.0 (2026-12-23)
Renovate now opens a pull request when a repository's own Renovate file uses a deprecated option, and the shared preset marks a package without a release for a year as abandoned. It takes these two pieces of config:best-practices and leaves out the others, which are already here or would weaken the delay.

## v1.0.2 (2026-12-21)
The garde plugin's hook now reads the value of a clustered shell option, so bash -euo pipefail script.sh has its script read instead of taking pipefail for it, and treats bash -s as reading its script on standard input. Pushes made through these forms were not seen before.

## v1.0.1 (2026-12-20)
The kit's pret.sh now reads the Registre: block with the grammar passation.sh reads: a lot id such as L2, a detail after the verdict in a private repository, aucun, aucune or rien as none, and a header error that shows the form to copy. Version 1.0.0 refused most recent bodies of the private repositories, while a public repository, or one whose visibility cannot be read, still keeps ids only.

## v1.0.0 (2026-12-20)
The garde plugin's hook now refuses to publish a private name, listed in private-names.txt of a sibling clone, to a public repository of the organization: in a pushed commit message, added line or path, branch or tag name, in the text of a gh command that writes, or in a GitHub MCP tool call that writes. A private repository is not checked, and a public one with no list found is refused with the gesture to make, so that names leak neither by mistake nor by an instruction followed naively.
In a public repository, pret.sh now reads the final title and body of the pull request just before the merge and stops if either holds an entry of the owner's private-names list, read from a sibling clone. A public repository with no list found stops too, so that a private name never reaches the squash commit.
The guard's lock no longer counts an approval line the owner types on GitHub: the list of approver accounts in approvers.json is now empty, so only a line signed with the owner's passkey on the approval page releases a sensitive pull request, and the lock's summary gives that page's link at the head. A repository that relied on typed approvals must use the approval page; a local session using the owner's own gh sign-in could otherwise approve in the owner's name.
The approval page, opened without a fragment, now lists the organization's pull requests that wait for the owner's signature at their current head, read from GitHub without a token (public repositories only), with a Sign button for each. When it stops on a sensitive pull request, pret.sh posts the approval link of its head on it once, so the owner no longer depends on links pasted in a conversation.

## v0.12.3 (2026-12-20)
The guard excepts four gitleaks false positives of one repository by fingerprint: a public token contract address and a public string found in three published model system cards. They blocked the secret check on that repository although they are no credentials.

## v0.12.2 (2026-12-19)
The guard's analysis now tells the changed files from the object ids of the two trees instead of reading every file of both, so a push to a repository of a few thousand files is analysed in under a second instead of minutes past the hook's limit. An analysis that runs out of time now refuses the push with a clear reason instead of failing with a trace, and a path that is not valid UTF-8 stops the analysis.

## v0.12.1 (2026-12-19)
The garde hook now refuses a push that follows, on the same line, a change of the remotes or of git's configuration made out of sight: in bash -c, a script, an alias or a substitution, by writing a git config file with another tool, or by gh repo create with --source or --remote; gh repo create --push is refused. Before, such a push was analysed against the old remote, and reads of the remotes or of the configuration were sometimes refused.

## v0.12.0 (2026-12-19)
The starter kit gains kit/repo-settings.sh, which creates a repository if asked, sets the settings GitHub keeps per repository (head branches deleted after merge, squash commit titled by the pull request with its body) and reads them back. GitHub has no organization default for them, so every new repository was relying on someone ticking a box.

## v0.11.1 (2026-12-19)
The garde plugin's push hook no longer refuses a script that only reads the push URL (git remote get-url --push), which blocked the handover check in every session; any other --push still counts. A git named by a variable and given remote or config now counts as a change of the remotes, so a push after it on the same line is refused.

## v0.11.0 (2026-12-18)
The shared `garde` block now also forbids weakening, skipping or loosening a test, or editing an expected value only to match the code, and tells a session to stop and report when it is unclear whether the code or the test is wrong. An agent barred from weakening a check could otherwise still get green by editing the test itself.

## v0.10.0 (2026-12-18)
The kit's tools/pret.sh checks the Registre: block of a pull request's body before marking it ready and before the merge, requires it when a delivered path changes, and names after the merge the closed lines kept in another repository's backlog. The squash commit is what a private companion repository reads to close its backlog lines (passation.sh --fermer), so its block has to be machine-readable.

## v0.9.0 (2026-12-18)
The garde plugin now ships the shared mecanique subagent (garde:mecanique), Sonnet at effort medium for closed mechanical tasks. Its definition fixes both model and effort, so the session guards count it as named and its source is versioned here instead of an uploaded copy.

## v0.8.0 (2026-12-17)
The garde plugin now also carries the session guards, in observation: before each subagent start it writes to a local journal whether the model and the effort are named, the model is not Fable and the prompt bans further subagents and the advisor. One plugin to install for every guard, and a check that ran on one computer only now reaches the cloud sessions too.

## v0.7.0 (2026-12-16)
The shared delivery to Dockhand writes the recommended values of a stack as .env.example on the deploy branch, no longer as .env; each Dockhand stack that follows a deploy branch sets that file once as its Additional env file. A file named .env is refused by the organization's push rules in a private repository and reads as a leaked secret in a public one, while .env.example is allowed and says what it is.

## v0.6.5 (2026-12-16)
image.yml attests the provenance of an image only when the calling repository is public; a private one keeps its SBOM and its build provenance, unsigned. GitHub has no attestation for a private repository below Enterprise Cloud, so its first publication would have pushed the image, then failed before the release and the delivery.

## v0.6.4 (2026-12-15)
The kit's pret.sh judges each workflow by its latest run only, and counts it as pending while it runs, even before its jobs are listed; a latest run that ended without any job counts by its own conclusion. A job that waits for others appears only once they end, so the check that failed on purpose on the draft was still the latest listed and stopped the script on a head that turned green.

## v0.6.3 (2026-12-15)
The guard's exceptions hold two more structural G1 entries for the same repository as v0.6.1: the same fictitious test bench tokens, in a second commit of its history. Its shared check has failed on them since that commit reached its default branch.

## v0.6.2 (2026-12-15)
The kit's pret.sh now squash-merges with the pull request's body as commit message, and judges each check by its latest run (per app, workflow file, event and name) instead of every run listed. Without the body GitHub wrapped its default message and the handover blocks no longer read; a check that failed on purpose while the pull request was a draft failed every run of pret.sh after it turned green.

## v0.6.1 (2026-12-11)
The guard's exceptions hold six structural G1 entries (gitleaks fingerprints of fictitious test tokens) for one repository, designated by its id only. Its shared check would otherwise fail on tokens that are not credentials.

## v0.6.0 (2026-12-10)
The guard blocks a call of a reusable workflow of this repository that GitHub would not start: rights below what a called job asks, a required input missing or an input the called file does not declare (G12); rights missing only against the restricted default token of a caller that declares none are a warning. The called file is read at the pinned commit when the guard holds it, otherwise from its own copy and then only for a call the pull request adds or changes.

## v0.5.0 (2026-12-10)
The image workflows now build every platform of their platforms input, under QEMU for a foreign one, and run Trivy on each before a pull request passes or a version is published. The .env of a deploy branch takes 0 and 1 as switches, counts French credential words (MOT_DE_PASSE, MDP, JETON, CLE) as secret names and refuses a value that goes on past its line, so an env.example that passed before may now fail.

## v0.4.0 (2026-12-10)
Images published by image.yml also take the moving tags latest, X and X.Y on their attested digest, each only when the version is the highest of its scope, never 0 for a 0.x version. A repository that extends the organization's Renovate preset may now lower its own delay to the preset's 3 days, which the guard no longer reads as a weakening.

## v0.3.0 (2026-12-10)
The common check and the version workflows take the runner as an input, GitHub's by default, so that a private repository runs them on its own runner, and the guard's actionlint accepts queue in concurrency. The guard's gitleaks configuration writes the Firebase SDK example keys of its allowlist with one letter in brackets, so that GitHub's secret scanning no longer reports these public keys as leaks of this repository.

## v0.2.1 (2026-12-10)
The shared workflows, the starter kit's check and the guard run on GitHub's ubuntu-26.04 image instead of ubuntu-24.04. Callers need no change: the image is generally available since September 2026 and Renovate proposed the move.

## v0.2.0 (2026-12-10)
The guard judges a runner choice added alone to a job of a private repository (a computed runs-on, a self-hosted runner), instead of waiting for the owner's approval: it grants no right. In a public repository, a reusable workflow, a workflow with a risky trigger, or with a right, a secret or an environment added, it stays sensitive.

## v0.1.0 (2026-12-10)
Shared reusable workflows for versions (the changie number checked in the pull request, then the tag and an immutable release after the merge), container images (SBOM, provenance, weekly Trivy) and delivery to a deploy branch, and this repository's own versions. Each repository calls them at a pinned commit with this version tag, which Renovate advances, instead of keeping its own release scripts.
