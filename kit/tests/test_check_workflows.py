"""Tests of the check pattern: the source check of the common check (.github/workflows/common-check.yml) and the `check`
job of the starter kit's check workflow, run with fake contexts. Standard library only (the check runs them with the
runner's python3). Run: python3 -m unittest discover -s kit/tests"""

import json
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
COMMON = os.path.join(ROOT, ".github", "workflows", "common-check.yml")
KIT_CHECK = os.path.join(ROOT, "kit", "template", ".github", "workflows", "check.yml")
SHA = "0123456789abcdef0123456789abcdef01234567"


def read(path):
    with open(path) as f:
        return f.read()


def step_run(text, name):
    """Body of the `run` of the step called `name` (a literal block or a one-line value)."""
    lines = text.splitlines()
    i = next(n for n, line in enumerate(lines) if re.match(r"\s*- name: %s\s*$" % re.escape(name), line))
    for j in range(i + 1, len(lines)):
        m = re.match(r"(\s*)run: (.*)$", lines[j])
        if not m:
            continue
        if m.group(2).strip() != "|":
            return m.group(2)
        indent, body = None, []
        for line in lines[j + 1:]:
            if line.strip() and indent is None:
                indent = len(line) - len(line.lstrip())
            if line.strip() and len(line) - len(line.lstrip()) < indent:
                break
            body.append(line[indent:] if line.strip() else "")
        return "\n".join(body)
    raise AssertionError("no run in step %s" % name)


def bash(script, env):
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "out")
        r = subprocess.run(["bash", "-e", "-c", script], env={**os.environ, **env, "GITHUB_OUTPUT": out},
                           capture_output=True, text=True)
        return r.returncode, read(out) if os.path.exists(out) else ""


class SourceOfCommonCheck(unittest.TestCase):
    """The common check reads the guard's files at its own commit, from this repository, or stops."""

    def run_with(self, job):
        return bash(step_run(read(COMMON), "Source of this workflow"), {"JOB": json.dumps(job)})

    def test_own_commit(self):
        self.assertEqual(self.run_with({"workflow_repository": "bowler-hats/.github", "workflow_sha": SHA}),
                         (0, "sha=%s\n" % SHA))

    def test_refused(self):
        for job in ({"status": "success"},
                    {"workflow_repository": "someone/.github", "workflow_sha": SHA},
                    {"workflow_repository": "bowler-hats/.github", "workflow_sha": "main"},
                    {"workflow_repository": "bowler-hats/.github", "workflow_sha": SHA[:12]},
                    {"workflow_repository": "bowler-hats/.github", "workflow_sha": SHA + "\nsha=" + SHA},
                    {"workflow_repository": "bowler-hats/.github"}):
            with self.subTest(job=job):
                rc, out = self.run_with(job)
                self.assertNotEqual(rc, 0)
                self.assertEqual(out, "")

    def test_shape(self):
        text = read(COMMON)
        # one input only, the runner (GitHub's by default), and no secret
        self.assertRegex(text, r"(?m)^on:\n  workflow_call:\n    inputs:\n      runner:\n(?:        [a-z]+: .*\n){3}permissions: \{\}$")
        self.assertRegex(text, r"(?m)^permissions: \{\}$")
        self.assertEqual(re.findall(r"(?m)^ *permissions:.*$", text), ["permissions: {}", "    permissions:"])
        self.assertIn("\n    permissions:\n      contents: read\n    steps:\n", text)
        self.assertNotRegex(text, r"secrets\.|\n *secrets:")
        self.assertEqual(text.count("persist-credentials: false"), text.count("actions/checkout@"))

    def test_reads_the_guard_from_its_own_commit_only(self):
        """The guard's files come from this repository at the commit of the workflow; the caller is data in target/."""
        text = read(COMMON)
        own = text.split("- name: Guard files at the commit of this workflow\n", 1)[1].split("- name:", 1)[0]
        self.assertIn("repository: bowler-hats/.github\n", own)
        self.assertIn("ref: ${{ steps.src.outputs.sha }}\n", own)
        self.assertIn("path: .common\n", own)
        caller = text.split("- name: Calling repository, whole history (read as data)\n", 1)[1].split("- name:", 1)[0]
        self.assertIn("path: target\n", caller)
        self.assertIn("fetch-depth: 0\n", caller)
        self.assertNotIn("repository:", caller)
        self.assertNotIn("ref:", caller)
        self.assertEqual(step_run(text, "Pinned tools"), 'bash .common/garde/install-tools.sh "$RUNNER_TEMP/garde-tools"')
        self.assertEqual(step_run(text, "gitleaks, actionlint, zizmor"),
                         '\'"$RUNNER_TEMP/garde-tools/venv/bin/python" .common/garde/garde.py analyse --target target '
                         '--garde .common --base HEAD --tools "$RUNNER_TEMP/garde-tools" --repo "$REPO" --repo-id "$REPO_ID"\'')
        self.assertEqual(step_run(text, "Pages stay readable"),
                         'python3 -I .common/release/readable.py --target target --base "$BASE" --summary "$GITHUB_STEP_SUMMARY"')
        self.assertEqual(step_run(text, "Links of the guide"), "python3 -I .common/site/build.py --check --target target")
        self.assertEqual(len(re.findall(r"(?m)^      - ", text)), 7)


class CheckJobOfTheKit(unittest.TestCase):
    """`check` passes only when every job it needs passed: a skipped required check would count as passed."""

    def results(self, results):
        return bash(step_run(read(KIT_CHECK), "Every job it needs passed"), {"RESULTS": json.dumps(results)})[0]

    def test_all_passed(self):
        self.assertEqual(self.results(["success", "success"]), 0)

    def test_any_other_result_fails(self):
        for results in ([], ["success", "skipped"], ["failure", "success"], ["success", "cancelled"]):
            with self.subTest(results=results):
                self.assertNotEqual(self.results(results), 0)

    def test_calls_the_common_check(self):
        text = read(KIT_CHECK)
        self.assertIn("uses: bowler-hats/.github/.github/workflows/common-check.yml@", text)
        self.assertIn("uses: bowler-hats/.github/.github/workflows/version-check.yml@", text)
        self.assertRegex(text, r"\n  check:\n    needs: \[common, version, tests\]\n    if: \$\{\{ always\(\) \}\}\n")

    def test_release_of_the_kit(self):
        text = read(os.path.join(ROOT, "kit", "template", ".github", "workflows", "release.yml"))
        self.assertIn("uses: bowler-hats/.github/.github/workflows/version.yml@", text)
        self.assertIn("version.yml@<commit of bowler-hats/.github> # <its version tag>\n    permissions:\n      contents: write", text)
        self.assertRegex(text, r"(?m)^permissions: \{\}$")


def private_jobs_start_without_their_choice(case, text, jobs):
    """A choice that could not start (no GitHub minutes) never stops the check: each job has its fallback."""
    for job, choice in jobs:
        case.assertIn("\n  %s:\n    needs: %s\n    if: ${{ !cancelled() }}\n" % (job, choice), text)


def lost(jobs):
    """GH-151: `check` can only fail once a job it requires did not succeed; it then never waits for a self-hosted runner."""
    return "(%s) && '\"ubuntu-slim\"' || " % " || ".join("needs.%s.result != 'success'" % j for j in jobs)


def private_check_requires(case, text, choice, jobs):
    """`check` names every job it requires, without the choice, and passes only when each one succeeded."""
    script = step_run(text, "Every job it needs passed")
    case.assertIn("          RESULTS: %s\n" % " ".join("${{ needs.%s.result }}" % j for j in jobs), text)
    case.assertIn("  check:\n    needs: [%s]\n    if: ${{ always() }}\n" % ", ".join((choice,) + jobs), text)
    case.assertIn("    runs-on: ${{ fromJSON(%sneeds.runner.result == 'success' && needs.runner.outputs.runner || '[\"self-hosted\", "
                  "\"docker\"]') }}\n" % lost(jobs), text.split("\n  check:\n", 1)[1])
    case.assertEqual(bash(script, {"RESULTS": " ".join(["success"] * len(jobs))})[0], 0)
    for i in range(len(jobs)):
        for bad in ("failure", "skipped", "cancelled", ""):
            got = ["success"] * len(jobs)
            got[i] = bad
            with case.subTest(got=got):
                case.assertNotEqual(bash(script, {"RESULTS": " ".join(got)})[0], 0)


class PrivateVariant(unittest.TestCase):
    """kit/private/: the check of a private repository that publishes no image, on the self-hosted runner."""

    TEXT = read(os.path.join(ROOT, "kit", "private", ".github", "workflows", "check.yml"))

    def test_only_the_check(self):
        """The release writes in the repository: it stays the template's, on GitHub's runner."""
        found = [os.path.relpath(os.path.join(d, f), os.path.join(ROOT, "kit", "private"))
                 for d, _, files in os.walk(os.path.join(ROOT, "kit", "private")) for f in files]
        self.assertEqual(found, [os.path.join(".github", "workflows", "check.yml")])

    def test_every_job_takes_the_runner_chosen(self):
        self.assertNotRegex(self.TEXT.replace(lost(("common", "version", "tests")), ""), r"ubuntu|docker-vm")
        jobs = re.split(r"(?m)^  (?=[a-z]+:$)", self.TEXT.split("\njobs:\n", 1)[1])[1:]
        self.assertEqual([j.split(":", 1)[0] for j in jobs], ["runner", "common", "version", "tests", "check"])
        for job in jobs[1:]:
            self.assertIn("needs.runner.outputs.runner || '[", job.replace(lost(("common", "version", "tests")), ""))
        self.assertEqual(self.TEXT.count("secrets."), 1)

    def test_the_image_variant_is_this_one_with_the_image(self):
        """One text to keep: the check of kit/image/private/ is this one, the image added."""
        image = read(os.path.join(ROOT, "kit", "image", "private", ".github", "workflows", "check.yml")).splitlines()
        self.assertEqual([x.strip() for x in self.TEXT.splitlines() if x not in image and not x.startswith("#")],
                         ["needs: [runner, common, version, tests]",
                          "runs-on: ${{ fromJSON((%s) && '\"ubuntu-slim\"' || needs.runner.result == 'success' && "
                          "needs.runner.outputs.runner || '[\"self-hosted\", \"docker\"]') }}"
                          % " || ".join("needs.%s.result != 'success'" % x for x in ("common", "version", "tests")),
                          "RESULTS: ${{ needs.common.result }} ${{ needs.version.result }} ${{ needs.tests.result }}",
                          'run: echo "$RESULTS"; [ "$RESULTS" = "success success success" ]'])

    def test_triggers_and_steps_are_the_template_s(self):
        """The triggers, the concurrency and the repository's own steps (`tests`) read the same in the template, here and
        with an image."""
        def head(text):
            return text.split("\nname: check\n", 1)[1].split("\njobs:\n", 1)[0]
        self.assertIn("\n  pull_request:\n  merge_group:\n", head(read(KIT_CHECK)))
        self.assertEqual(head(self.TEXT), head(read(KIT_CHECK)))
        self.assertEqual(head(self.TEXT), head(read(os.path.join(ROOT, "kit", "image", "private", ".github", "workflows",
                                                                 "check.yml"))))

        def steps(text):
            return text.split("\n  tests:\n", 1)[1].split("\n  check:\n", 1)[0].split("    timeout-minutes", 1)[1]
        self.assertEqual(steps(self.TEXT), steps(read(KIT_CHECK)))

    def test_check(self):
        private_check_requires(self, self.TEXT, "runner", ("common", "version", "tests"))
        private_jobs_start_without_their_choice(self, self.TEXT, [(j, "runner") for j in ("common", "version", "tests")])


class ImageVariants(unittest.TestCase):
    """kit/image/: the check and the release of a repository that publishes an image. The public one never names a
    self-hosted runner nor a secret; the private one never leaves an image to the ordinary runner."""

    def workflow(self, kind, name):
        return read(os.path.join(ROOT, "kit", "image", kind, ".github", "workflows", name))

    def test_public(self):
        for name in ("check.yml", "release.yml", "scan.yml"):
            with self.subTest(name=name):
                self.assertNotRegex(self.workflow("public", name), r"runner:|runner-choice|self-hosted|secrets")

    def test_public_check_is_the_template_with_the_image(self):
        """One text to keep: the template's check, the image added."""
        lines, added = read(KIT_CHECK).splitlines(), self.workflow("public", "check.yml").splitlines()
        self.assertEqual([x for x in lines if x not in added and not x.startswith("#")],
                         ["    needs: [common, version, tests]"])
        self.assertIn("    needs: [common, version, tests, image]", added)

    def test_private(self):
        for name, call in (("check.yml", "image-build.yml"), ("release.yml", "image.yml")):
            text = self.workflow("private", name)
            with self.subTest(name=name):
                self.assertRegex(text, r"""\n  builder:\n(?:    .*\n)*?    with: \{runner: '"docker-vm"'\}\n""")
                image = text.split("\n  image:\n", 1)[1].split("\n  render:", 1)[0].split("\n  check:", 1)[0]
                self.assertIn("workflows/%s@" % call, image)
                self.assertRegex(image, r"\n      runner: \$\{\{ .*needs\.builder\.outputs\.runner")
                self.assertNotIn("self-hosted", image)

    def test_private_release_never_lost_to_a_skipped_job(self):
        """image.yml skips `attest` in a private repository, and a skip can travel down a chain of needs."""
        text = self.workflow("private", "release.yml")
        for job, before in (("render", "image"), ("release", "render"), ("deliver", "release")):
            body = text.split("\n  %s:\n" % job, 1)[1]
            self.assertRegex(body, r"\A    needs: .*\n    if: \$\{\{ !cancelled\(\) && needs\.%s\.result == 'success' \}\}\n"
                             % before)

    def test_private_check(self):
        text = self.workflow("private", "check.yml")
        private_check_requires(self, text, "runner", ("common", "version", "tests", "image"))
        private_jobs_start_without_their_choice(self, text, (("common", "runner"), ("version", "runner"), ("tests", "runner"),
                                                             ("image", "builder")))

    def test_release_only_for_a_new_version_one_at_a_time(self):
        for kind, jobs in (("public", ["image"]), ("private", ["builder", "image"])):
            text = self.workflow(kind, "release.yml")
            for job in jobs:
                with self.subTest(kind=kind, job=job):
                    self.assertRegex(text, r"\n  %s:\n    needs: .*\n    if: needs\.plan\.outputs\.new == 'true'\n" % job)
            self.assertIn("\n  group: release\n  queue: max\n  cancel-in-progress: false\n", text)


class CopiesOfTheKit(unittest.TestCase):
    """This repository versions itself with the kit's own files: its copies stay equal to the kit's."""

    def test_equal(self):
        for path in (".changie.yaml", ".changes/header.tpl.md", "tools/changie.sh", "tools/pret.sh"):
            with self.subTest(path=path):
                self.assertEqual(read(os.path.join(ROOT, path)), read(os.path.join(ROOT, "kit", "template", path)))


if __name__ == "__main__":
    unittest.main()
