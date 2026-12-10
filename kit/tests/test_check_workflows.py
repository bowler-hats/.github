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
        self.assertEqual(len(re.findall(r"(?m)^      - ", text)), 5)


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


class CopiesOfTheKit(unittest.TestCase):
    """This repository versions itself with the kit's own files: its copies stay equal to the kit's."""

    def test_equal(self):
        for path in (".changie.yaml", ".changes/header.tpl.md", "tools/changie.sh", "tools/pret.sh"):
            with self.subTest(path=path):
                self.assertEqual(read(os.path.join(ROOT, path)), read(os.path.join(ROOT, "kit", "template", path)))


if __name__ == "__main__":
    unittest.main()
