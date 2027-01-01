"""Tests of the release scripts read by the shared workflows (release/): the version check of a pull request, with
the pinned changie of the starter kit (downloaded once, checked against its SHA-256) on scratch repositories; the
publication of a version and the deploy branch, against a fake `gh`; the `.env.example` of a deploy branch; and the shape of
the shared workflows (rights per job, sources read at their own commit). Standard library only.
Run: python3 -m unittest discover -s release/tests   (GARDE_TOOLS: the guard's tools, for a real gitleaks)"""

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
RELEASE = os.path.join(ROOT, "release")
KIT = os.path.join(ROOT, "kit", "template")
CHANGIE = os.path.join(KIT, "tools", "changie.sh")
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
sys.path.insert(0, RELEASE)
sys.path.insert(0, os.path.join(ROOT, "kit", "tests"))
import dotenv  # noqa: E402
from test_check_workflows import step_run  # noqa: E402

DIGEST = "sha256:" + "b" * 64


def sh(cwd, *args, env=None, check=True):
    r = subprocess.run(list(args), cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})})
    if check and r.returncode != 0:
        raise AssertionError("%s failed: %s%s" % (args, r.stdout, r.stderr))
    return r


def git(d, *args):
    return sh(d, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
              *args).stdout.strip()


def write(d, files):
    for p, t in files.items():
        full = os.path.join(d, p)
        if t is None:
            os.remove(full)
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(t)


def text_of(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def commit(d, message, files=None):
    write(d, files or {})
    git(d, "add", "-A")
    git(d, "commit", "-q", "--allow-empty", "-m", message)
    return git(d, "rev-parse", "HEAD")


class VersionCheck(unittest.TestCase):
    """release/version-check.sh: the version a pull request carries was computed by changie on its base."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.d = os.path.join(self.tmp, "repo")
        shutil.copytree(KIT, self.d, ignore=shutil.ignore_patterns("dev", "README.md", "CLAUDE.md"))
        git(self.d, "init", "-q", "-b", "main")
        self.base = commit(self.d, "base", {"app.txt": "x\n"})
        git(self.d, "checkout", "-q", "-b", "work")

    def changie(self, *args):
        return sh(self.d, "bash", CHANGIE, *args).stdout.strip()

    def feature(self, kind="Feature", files=None):
        commit(self.d, "change", files or {"app.txt": "y\n"})
        self.changie("new", "--kind", kind, "--body", "Adds y. It was missing.")
        commit(self.d, "fragment")

    def release(self):
        """What tools/pret.sh does: changie batch auto and merge, committed as Release vX.Y.Z."""
        self.changie("batch", "auto")
        self.changie("merge")
        v = self.changie("latest")
        commit(self.d, "Release " + v)
        return v

    def check(self, *flags, base=None):
        return sh(self.d, "bash", os.path.join(RELEASE, "version-check.sh"), *flags, base or self.base, "HEAD",
                  env={"CHANGIE": CHANGIE}, check=False)

    def assertFails(self, r, text):
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(text, r.stderr)

    def test_no_delivered_change(self):
        commit(self.d, "notes", {"dev/notes.md": "x\n", "README.md": "y\n"})
        r = self.check()
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_the_notes_are_compared_as_text(self):
        """Whatever the attributes of the files, the notes are those changie writes."""
        self.feature(files={"app.txt": "y\n", ".gitattributes": "CHANGELOG.md -diff\n.changes/** -diff\n"})
        v = self.release()
        self.assertEqual(self.check().returncode, 0)
        for p in (".changes/%s.md" % v, "CHANGELOG.md"):
            with open(os.path.join(self.d, p), "a", encoding="utf-8") as f:
                f.write("Another sentence.\n")
        git(self.d, "commit", "-qa", "--amend", "--no-edit")
        self.assertFails(self.check(), "is not what changie writes")

    def test_no_common_history_with_the_base(self):
        """GH-96: git refuses to compare, which used to read as nothing changed."""
        git(self.d, "checkout", "-q", "--orphan", "work2")
        commit(self.d, "unrelated", {"app.txt": "other\n"})
        self.assertFails(self.check(), "shares no history")
        self.assertFails(self.check("--squashed"), "shares no history")

    def test_a_failed_comparison_is_not_an_empty_one(self):
        """GH-96: any other error of git diff fails too."""
        self.feature()
        tree = git(self.d, "rev-parse", "HEAD^{tree}")
        os.remove(os.path.join(self.d, ".git", "objects", tree[:2], tree[2:]))
        self.assertFails(self.check(), "cannot compare")

    def test_a_file_of_the_base_git_cannot_read_is_not_an_absent_one(self):
        """GH-96: an unreadable CHANGELOG.md read as no version (any number is above), an unreadable tools/pret.conf as
        the starter kit's, wider."""
        git(self.d, "checkout", "-q", "main")
        write(self.d, {"CHANGELOG.md": "# Changelog\n\n## v1.0.0 (2026-12-01)\nOne.\n",
                       "tools/pret.conf": "NOT_DELIVERED='^dev/'\n"})
        commit(self.d, "base")
        self.base = git(self.d, "rev-parse", "HEAD")
        git(self.d, "checkout", "-q", "-B", "work", "main")
        commit(self.d, "typed", {"CHANGELOG.md": "# Changelog\n\n## v0.5.0 (2026-12-02)\nLower.\n",
                                 ".changes/v0.5.0.md": "Lower.\n", "app.txt": "x\n",
                                 "tools/pret.conf": "NOT_DELIVERED='^doc/'\n"})
        self.assertFails(self.check("--squashed"), "is not above v1.0.0")
        for path in ("CHANGELOG.md", "tools/pret.conf"):
            blob = git(self.d, "rev-parse", self.base + ":" + path)
            loose = os.path.join(self.d, ".git", "objects", blob[:2], blob[2:])
            os.rename(loose, loose + ".away")
            self.assertFails(self.check("--squashed"), "cannot read " + path)
            os.rename(loose + ".away", loose)

    def test_unreadable_fragments_are_not_absent_ones(self):
        """GH-96: a folder of fragments git cannot list, the same as in the base so that git diff never opens it."""
        git(self.d, "checkout", "-q", "main")
        commit(self.d, "base", {"CHANGELOG.md": "# Changelog\n\n## v1.0.0 (2026-12-01)\nOne.\n",
                                "tools/pret.conf": "NOT_DELIVERED='^dev/'\n",
                                ".changes/unreleased/.gitkeep": "", ".changes/unreleased/Fix-1.yaml": "kind: Fix\n"})
        self.base = git(self.d, "rev-parse", "HEAD")
        git(self.d, "checkout", "-q", "-B", "work", "main")
        commit(self.d, "typed", {"CHANGELOG.md": "# Changelog\n\n## v1.0.1 (2026-12-02)\nTwo.\n",
                                 ".changes/v1.0.1.md": "Two.\n", "app.txt": "x\n"})
        self.assertFails(self.check("--squashed"), "fragments left")
        tree = git(self.d, "rev-parse", "HEAD:.changes/unreleased")
        os.remove(os.path.join(self.d, ".git", "objects", tree[:2], tree[2:]))
        self.assertFails(self.check("--squashed"), "cannot read .changes/unreleased")

    def test_version_without_delivered_change(self):
        commit(self.d, "notes", {"CHANGELOG.md": "# Changelog\n\n## v9.0.0 (2026-12-09)\nTyped.\n"})
        self.assertFails(self.check(), "but no delivered path does")

    def test_computed_by_changie(self):
        self.feature()
        v = self.release()
        r = self.check()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, v), r.stderr)
        self.assertEqual(v, "v0.1.0")

    def test_first_version_where_the_base_has_no_changelog(self):
        git(self.d, "checkout", "-q", "main")
        git(self.d, "rm", "-q", "CHANGELOG.md")
        commit(self.d, "no changelog yet")
        self.base = git(self.d, "rev-parse", "HEAD")
        git(self.d, "checkout", "-q", "-B", "work", "main")
        write(self.d, {"CHANGELOG.md": "# Changelog\n"})
        self.feature()
        v = self.release()
        r = self.check()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, v), r.stderr)

    def test_delivered_path_moved_out(self):
        """A delivered file moved under a path that takes no version still changes what is delivered."""
        os.makedirs(os.path.join(self.d, "dev"), exist_ok=True)
        git(self.d, "mv", "app.txt", "dev/app.txt")
        commit(self.d, "move")
        self.assertFails(self.check(), "CHANGELOG.md has no version")

    def test_delivered_change_without_release(self):
        self.feature()
        self.assertFails(self.check(), "CHANGELOG.md has no version")

    def test_a_fragment_without_delivered_change_fails(self):
        commit(self.d, "notes", {"dev/notes.md": "x\n", ".changes/unreleased/.gitkeep": ""})
        self.assertEqual(self.check().returncode, 0)
        self.changie("new", "--kind", "Fix", "--body", "Notes. Told to nobody.")
        commit(self.d, "fragment")
        self.assertFails(self.check(), "so no fragment")

    def test_a_delivered_change_brings_its_own_fragment_with_a_text(self):
        git(self.d, "checkout", "-q", "main")
        self.changie("new", "--kind", "Fix", "--body", "Another change. Left behind.")
        self.base = commit(self.d, "left on the base")
        git(self.d, "checkout", "-q", "-B", "work", "main")
        commit(self.d, "change", {"app.txt": "y\n"})
        self.release()
        self.assertFails(self.check(), "no fragment of its own")
        for body in ('""', "", "''", '" "', "null", "|-"):
            git(self.d, "checkout", "-q", "-B", "work", "main")
            commit(self.d, "change", {"app.txt": "y\n", ".changes/unreleased/Fix-x.yaml":
                                      "kind: Fix\nbody: %s\ntime: 2026-12-01T00:00:00Z\n" % body})
            self.release()
            self.assertFails(self.check(), "has no text")

    def test_fragment_left(self):
        self.feature()
        self.release()
        self.changie("new", "--kind", "Fix", "--body", "Another. Late.")
        commit(self.d, "late fragment")
        self.assertFails(self.check(), "fragments left")

    def test_typed_number(self):
        self.feature()
        self.changie("batch", "auto")
        self.changie("merge")
        for p in os.listdir(os.path.join(self.d, ".changes")):
            if p.startswith("v0.1.0"):
                os.rename(os.path.join(self.d, ".changes", p), os.path.join(self.d, ".changes", "v2.0.0.md"))
        with open(os.path.join(self.d, "CHANGELOG.md"), encoding="utf-8") as f:
            text = f.read().replace("v0.1.0", "v2.0.0")
        commit(self.d, "Release v2.0.0", {"CHANGELOG.md": text})
        self.assertFails(self.check(), "names v2.0.0, changie computes v0.1.0")

    def test_code_in_the_release_commit(self):
        self.feature()
        self.changie("batch", "auto")
        self.changie("merge")
        commit(self.d, "Release v0.1.0", {"app.txt": "smuggled\n"})
        self.assertFails(self.check(), "changes more than .changes/ and CHANGELOG.md")

    def test_change_after_the_release(self):
        self.feature()
        self.release()
        commit(self.d, "after", {"app.txt": "z\n"})
        self.assertFails(self.check(), "changed after the release commit")

    def test_notes_after_the_release_pass(self):
        self.feature()
        v = self.release()
        commit(self.d, "notes", {"dev/notes.md": "x\n"})
        self.assertEqual(self.check().stdout.strip(), v)

    def test_reverted_release_is_not_counted(self):
        self.feature()
        self.release()
        git(self.d, "revert", "--no-edit", "HEAD")
        self.assertFails(self.check(), "CHANGELOG.md has no version")

    def test_written_on_an_older_base(self):
        self.feature()
        self.release()
        git(self.d, "checkout", "-q", "main")
        newer = commit(self.d, "main moves", {"other.txt": "o\n"})
        git(self.d, "checkout", "-q", "work")
        self.assertFails(self.check(base=newer), "written on an older base")
        git(self.d, "merge", "-q", "--no-edit", "main")
        self.assertFails(self.check(base=newer), "changed after the release commit")

    def test_not_above_the_base(self):
        git(self.d, "checkout", "-q", "main")
        commit(self.d, "released", {"CHANGELOG.md": "# Changelog\n\n## v0.1.0 (2026-12-01)\nFirst.\n",
                                    ".changes/v0.1.0.md": "## v0.1.0 (2026-12-01)\nFirst.\n"})
        self.base = git(self.d, "rev-parse", "HEAD")
        git(self.d, "checkout", "-q", "-B", "work", "main")
        commit(self.d, "change", {"app.txt": "y\n"})
        commit(self.d, "Release v0.1.0", {".changes/v0.1.0.md": "## v0.1.0 (2026-12-01)\nFirst again.\n"})
        self.assertFails(self.check(), "is not above v0.1.0")

    def test_squashed(self):
        self.feature()
        v = self.release()
        git(self.d, "checkout", "-q", "main")
        git(self.d, "merge", "-q", "--squash", "work")
        git(self.d, "commit", "-q", "-m", "Squashed")
        r = self.check("--squashed")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, v), r.stderr)
        self.assertFails(self.check(), "no \"Release vX.Y.Z\" commit")

    def test_not_delivered_from_pret_conf(self):
        write(self.d, {"tools/pret.conf": "NOT_DELIVERED='^(app\\.txt|dev/)'\n"})
        commit(self.d, "conf")
        self.base = git(self.d, "rev-parse", "HEAD")
        commit(self.d, "change", {"app.txt": "y\n"})
        self.assertEqual(self.check().returncode, 0)
        write(self.d, {"tools/pret.conf": 'NOT_DELIVERED="$(touch /tmp/x)"\n'})
        self.base = commit(self.d, "conf")
        commit(self.d, "change", {"app.txt": "z\n"})
        self.assertFails(self.check(), "must be one line, single-quoted")

    def test_not_delivered_read_at_the_base(self):
        """A pull request does not choose what it delivers: widening NOT_DELIVERED takes effect after it merges."""
        commit(self.d, "change", {"app.txt": "y\n", "tools/pret.conf": "NOT_DELIVERED='.*'\n"})
        self.assertFails(self.check(), "CHANGELOG.md has no version")

    def test_links_under_changes(self):
        self.feature()
        v = self.release()
        notes = os.path.join(self.d, ".changes", v + ".md")
        os.remove(notes)
        os.symlink("/proc/self/environ", notes)
        commit(self.d, "Release " + v)
        self.assertFails(self.check(), "not regular files")
        self.assertFails(self.check("--squashed"), "not regular files")

    def test_inputs_of_changie_are_the_base(self):
        """Changie's configuration and versions are the base's: a version file, a configuration or notes changed by
        the pull request do not make the number."""
        cases = {
            "version file": lambda: write(self.d, {".changes/v5.0.0.md": "## v5.0.0 (2026-12-01)\nFake.\n"}),
            "configuration": lambda: write(self.d, {".changie.yaml": text_of(os.path.join(self.d, ".changie.yaml"))
                                                    .replace("auto: major", "auto: patch")}),
        }
        for name, edit in cases.items():
            with self.subTest(case=name):
                git(self.d, "checkout", "-q", "-B", "work", self.base)
                git(self.d, "clean", "-qfdx")
                self.feature()
                edit()
                commit(self.d, "edit")
                self.release()
                self.assertFails(self.check(), "before the release commit")
        git(self.d, "checkout", "-q", "-B", "work", self.base)
        git(self.d, "clean", "-qfdx")
        self.feature()
        v = self.release()
        notes = os.path.join(self.d, ".changes", v + ".md")
        with open(notes, encoding="utf-8") as f:
            text = f.read()
        git(self.d, "reset", "-q", "--soft", "HEAD~1")
        write(self.d, {".changes/%s.md" % v: text + "Typed by hand.\n"})
        commit(self.d, "Release " + v)
        self.assertFails(self.check(), "is not what changie writes")


class VersionCheckByHand(unittest.TestCase):
    """version-check.yml started by hand or on a schedule: checked against the default branch as it is now
    (GH-82)."""
    setUp, changie, feature, release = VersionCheck.setUp, VersionCheck.changie, VersionCheck.feature, \
        VersionCheck.release

    @staticmethod
    def workflow():
        with open(os.path.join(ROOT, ".github", "workflows", "version-check.yml"), encoding="utf-8") as f:
            return f.read()

    def test_events_the_workflow_accepts(self):
        run = re.search(r"- name: Source of this workflow\n.*?run: \|\n(.*?)(?=\n      - )", self.workflow(),
                        re.S).group(1)
        script = "\n".join(line[10:] for line in run.splitlines())
        job = json.dumps({"workflow_repository": "bowler-hats/.github", "workflow_sha": "a" * 40})
        for event, ok in (("pull_request", True), ("merge_group", True), ("push", True), ("workflow_dispatch", True),
                          ("schedule", True), ("pull_request_target", False), ("", False)):
            r = sh(self.d, "bash", "-ec", script, env={"JOB": job, "EVENT": event, "GITHUB_OUTPUT": os.devnull},
                   check=False)
            self.assertEqual(r.returncode == 0, ok, (event, r.stdout))

    def test_inputs_of_the_step(self):
        text = self.workflow()
        self.assertIn("\n          EVENT: ${{ github.event_name }}\n          BASE: ", text)
        self.assertIn("\n          DEFAULT: ${{ github.event.repository.default_branch }}\n", text)
        # The event's commit of the base can be an old one (GH-116).
        self.assertIn("\n          BASE_REF: ${{ github.event.pull_request.base.ref }}\n", text)
        self.assertNotIn("pull_request.base.sha", text)
        # Never --squashed from outside for a run by hand: a typed number would pass without its release commit.
        self.assertIn("\n          SQUASHED: ${{ (github.event_name == 'merge_group' || github.event_name == 'push') "
                      "&& '--squashed' || '' }}\n", text)

    def test_by_hand_no_default_branch_fails(self):
        for default in ("", "gone", "main;true"):
            r, _ = self.step("workflow_dispatch", default)
            self.assertNotEqual(r.returncode, 0, default)
            self.assertIn("::error::", r.stdout, default)

    def test_by_hand_a_typed_version_on_an_up_to_date_branch_fails(self):
        self.feature()
        v = self.release()
        git(self.d, "reset", "-q", "--soft", "main")
        commit(self.d, "typed")
        r, _ = self.step("workflow_dispatch")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('no "Release vX.Y.Z" commit', r.stdout + r.stderr, v)

    def step(self, event, default="main", base="", base_ref="main"):
        text = self.workflow()
        run = re.search(r"- name: Version computed by changie on the base\n.*?run: \|\n(.*?)(?=\n  [a-z]|\Z)", text,
                        re.S).group(1)
        script = "\n".join(line[10:] for line in run.splitlines())
        ws = os.path.join(self.tmp, "ws")
        os.makedirs(ws, exist_ok=True)
        if not os.path.exists(os.path.join(ws, ".common")):
            os.symlink(ROOT, os.path.join(ws, ".common"))
        out = os.path.join(self.tmp, "output")
        open(out, "w").close()
        for name in {"main", base_ref} & set(git(self.d, "branch", "--format=%(refname:short)").split()):
            git(self.d, "update-ref", "refs/remotes/origin/" + name, git(self.d, "rev-parse", name))
        env = {"EVENT": event, "BASE": base, "BASE_REF": base_ref, "DEFAULT": default, "SQUASHED": "", "GITHUB_WORKSPACE": ws,
               "GITHUB_OUTPUT": out}
        r = sh(self.d, "bash", "-c", script, env=env, check=False)
        with open(out, encoding="utf-8") as f:
            return r, f.read().strip()

    def test_by_hand_a_branch_is_checked_against_the_default_branch(self):
        self.feature()
        r, _ = self.step("workflow_dispatch")
        self.assertNotEqual(r.returncode, 0, "a fragment without its release commit fails by hand too")
        v = self.release()
        r, out = self.step("schedule")
        self.assertEqual((r.returncode, out), (0, "version=" + v), r.stderr)

    def test_by_hand_on_the_default_branch_against_its_parent(self):
        self.feature()
        v = self.release()
        git(self.d, "checkout", "-q", "main")
        git(self.d, "merge", "-q", "--squash", "work")
        commit(self.d, "squashed")
        r, out = self.step("workflow_dispatch")
        self.assertEqual((r.returncode, out), (0, "version=" + v), r.stderr)
        commit(self.d, "typed", {"CHANGELOG.md": "# Changelog\n\n## v9.0.0 (2026-12-09)\nTyped.\n"})
        r, _ = self.step("workflow_dispatch")
        self.assertNotEqual(r.returncode, 0, "a version typed on the default branch fails by hand")

    def test_by_hand_the_default_branch_moved_on_since(self):
        started = git(self.d, "rev-parse", "main")
        self.feature()
        v = self.release()
        git(self.d, "checkout", "-q", "main")
        git(self.d, "merge", "-q", "--squash", "work")
        commit(self.d, "squashed")
        git(self.d, "checkout", "-q", "--detach", started)
        r, _ = self.step("workflow_dispatch")
        self.assertEqual(r.returncode, 0, "a commit the default branch holds is not compared with a later version")
        commit(self.d, "typed", {"CHANGELOG.md": "# Changelog\n\n## " + v + " (2026-12-09)\nTyped.\n"})
        commit(self.d, "delivered", {"src.txt": "late"})
        r, _ = self.step("workflow_dispatch")
        self.assertNotEqual(r.returncode, 0, "a version typed on a branch behind fails by hand")


    def test_a_pull_request_brought_up_to_date_is_checked_against_the_base_as_it_is_now(self):
        """GH-116: the event keeps the base's commit of the opening; the base then changed changie's files and a
        delivered path, and was merged into the branch."""
        opened = git(self.d, "rev-parse", "main")
        self.feature()
        git(self.d, "checkout", "-q", "main")
        commit(self.d, "elsewhere", {".changes/header.tpl.md": "# Changelog\n\nMoved on.\n", "src.txt": "theirs"})
        git(self.d, "checkout", "-q", "work")
        git(self.d, "merge", "-q", "--no-edit", "-X", "ours", "main")
        r, _ = self.step("pull_request", base=opened)
        self.assertNotEqual(r.returncode, 0, "a missing version is still seen")
        v = self.release()
        r, out = self.step("pull_request", base=opened)
        self.assertEqual((r.returncode, out), (0, "version=" + v), r.stderr)

    def test_a_pull_request_behind_its_base(self):
        self.feature()
        self.release()
        git(self.d, "checkout", "-q", "main")
        started = git(self.d, "rev-parse", "main")
        git(self.d, "merge", "-q", "--squash", "work")
        commit(self.d, "squashed")
        git(self.d, "checkout", "-q", "-b", "other", started)
        commit(self.d, "notes", {"README.md": "late"})
        r, _ = self.step("pull_request", base=started)
        self.assertEqual(r.returncode, 0, "it changes no version: " + r.stderr)
        commit(self.d, "typed", {"CHANGELOG.md": "# Changelog\n\n## v9.0.0 (2026-12-09)\nTyped.\n"})
        r, _ = self.step("pull_request", base=started)
        self.assertNotEqual(r.returncode, 0, "a typed version fails")
        git(self.d, "checkout", "-q", "-B", "late", started)
        git(self.d, "cherry-pick", "main..work")
        r, _ = self.step("pull_request", base=started)
        self.assertNotEqual(r.returncode, 0, "a version written on an older base than today's fails")

    def test_a_pull_request_into_another_branch(self):
        """Compared with the branch it goes into, not the default one; a branch that does not exist fails."""
        self.feature()
        self.release()
        git(self.d, "branch", "next")
        git(self.d, "checkout", "-q", "main")       # the default branch moves on: against it, this version is a late one
        git(self.d, "merge", "-q", "--squash", "work")
        commit(self.d, "squashed")
        git(self.d, "checkout", "-q", "work")
        commit(self.d, "notes", {"README.md": "notes"})
        r, _ = self.step("pull_request", base_ref="next")
        self.assertEqual(r.returncode, 0, r.stderr)
        r, _ = self.step("pull_request", base_ref="main")
        self.assertNotEqual(r.returncode, 0, "the default branch would give another answer")
        commit(self.d, "typed", {"CHANGELOG.md": "# Changelog\n\n## v9.0.0 (2026-12-09)\nTyped.\n"})
        r, _ = self.step("pull_request", base_ref="next")
        self.assertNotEqual(r.returncode, 0)
        r, _ = self.step("pull_request", base_ref="gone")
        self.assertNotEqual(r.returncode, 0)


class FakeGh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        with open(os.path.join(self.bin, "gh"), "w") as f:
            f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, os.path.join(HERE, "fake_gh.py")))
        os.chmod(os.path.join(self.bin, "gh"), 0o755)
        self.state = os.path.join(self.tmp, "state.json")
        self.log = os.path.join(self.tmp, "log")
        self.set_state({})
        tools = os.environ.get("GARDE_TOOLS", "")
        self.gitleaks = os.path.join(tools, "gitleaks") if tools else ""
        if not os.path.exists(self.gitleaks):
            self.gitleaks = os.path.join(self.bin, "gitleaks")
            with open(self.gitleaks, "w") as f:
                f.write("#!/bin/sh\nexit ${FAKE_GITLEAKS_EXIT:-0}\n")
            os.chmod(self.gitleaks, 0o755)
        self.noignore = os.path.join(self.tmp, "no-ignore")
        os.makedirs(self.noignore)

    def set_state(self, state):
        with open(self.state, "w") as f:
            json.dump(state, f)

    def get_state(self):
        with open(self.state) as f:
            return json.load(f)

    def env(self, **extra):
        return {"PATH": self.bin + os.pathsep + os.environ["PATH"], "FAKE_STATE": self.state, "FAKE_LOG": self.log,
                "GITHUB_REPOSITORY": "bowler-hats/example", **extra}

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(line) for line in f]


class VersionRelease(FakeGh):
    """release/version-release.sh: after a merge, the version is tagged and published once, files attached first."""

    def setUp(self):
        super().setUp()
        self.d = os.path.join(self.tmp, "repo")
        os.makedirs(self.d)
        git(self.d, "init", "-q", "-b", "main")
        self.sha = commit(self.d, "Merged", {
            "CHANGELOG.md": "# Changelog\n\nIntro.\n\n## v1.2.0 (2026-12-09)\nAdds y. It was missing.\n\n"
                            "## v1.1.0 (2026-12-01)\nOlder.\n",
            ".changes/v1.2.0.md": "## v1.2.0 (2026-12-09)\nAdds y. It was missing.\n"})

    def run_release(self, *args, **extra):
        out = os.path.join(self.tmp, "out")
        r = sh(self.d, "bash", os.path.join(RELEASE, "version-release.sh"), *args,
               env=self.env(GITHUB_SHA=self.sha, GITHUB_OUTPUT=out, GITLEAKS=self.gitleaks,
                            GITLEAKS_NO_IGNORE=self.noignore, **extra), check=False)
        outputs = {}
        if os.path.exists(out):
            with open(out) as f:
                outputs = dict(line.split("=", 1) for line in f.read().splitlines())
        return r, outputs

    def test_plan_of_a_new_version(self):
        r, o = self.run_release("plan")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(o, {"version": "v1.2.0", "new": "true", "released": "false"})
        self.assertNotIn("releases", self.get_state())

    def test_release_with_files(self):
        assets = os.path.join(self.tmp, "assets")
        write(assets, {"docker-compose.yml": "services: {}\n", "env.example": "# A=1\n"})
        r, o = self.run_release("release", assets)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(o, {"version": "v1.2.0", "new": "true", "released": "true"})
        [created] = self.get_state()["releases"]
        self.assertEqual(created[:5], ["v1.2.0", "--repo", "bowler-hats/example", "--target", self.sha])
        self.assertEqual(sorted(os.path.basename(p) for p in created if p.startswith(assets)),
                         ["docker-compose.yml", "env.example"])

    def test_links_are_not_read(self):
        """A link in place of the notes or of CHANGELOG.md would publish a file of the runner (its environment)."""
        os.remove(os.path.join(self.d, ".changes", "v1.2.0.md"))
        os.symlink("/proc/self/environ", os.path.join(self.d, ".changes", "v1.2.0.md"))
        self.sha = commit(self.d, "link")
        r, _ = self.run_release("release", GH_TOKEN="ghs_SHOULD_NOT_LEAK")
        self.assertIn("not a regular file", r.stderr)
        self.assertNotIn("releases", self.get_state())
        git(self.d, "rm", "-q", "--cached", ".changes/v1.2.0.md")
        os.remove(os.path.join(self.d, ".changes", "v1.2.0.md"))
        os.rename(os.path.join(self.d, "CHANGELOG.md"), os.path.join(self.d, "real.md"))
        os.symlink("real.md", os.path.join(self.d, "CHANGELOG.md"))
        self.sha = commit(self.d, "link")
        self.assertIn("not a regular file", self.run_release("plan")[0].stderr)

    def test_files_scanned_before_publishing(self):
        assets = os.path.join(self.tmp, "assets")
        if not self.gitleaks.startswith(self.bin):
            write(assets, {"env.example": "# NOTE=ghp_%s\n" % ("A1b2C3d4E5" * 4)[:36]})
            r, _ = self.run_release("release", assets)
        else:
            write(assets, {"env.example": "# A=1\n"})
            r, _ = self.run_release("release", assets, FAKE_GITLEAKS_EXIT="1")
        self.assertIn("gitleaks found a secret", r.stderr)
        self.assertNotIn("releases", self.get_state())
        self.gitleaks = ""
        self.assertIn("GITLEAKS is not set", self.run_release("release", assets)[0].stderr)

    def test_release_not_immutable_is_reported(self):
        self.set_state({"immutable": False})
        r, o = self.run_release("release")
        self.assertEqual(o["released"], "true", r.stderr)
        self.assertIn("is not immutable", r.stderr)

    def test_already_tagged(self):
        self.set_state({"tags": ["v1.2.0"]})
        r, o = self.run_release("release")
        self.assertEqual((r.returncode, o["new"], o["released"]), (0, "false", "false"), r.stderr)
        self.assertEqual(self.get_state().get("releases"), None)

    def test_no_version_yet(self):
        self.sha = commit(self.d, "reset", {"CHANGELOG.md": "# Changelog\n"})
        r, o = self.run_release("release")
        self.assertEqual((r.returncode, o["version"], o["released"]), (0, "", "false"), r.stderr)

    def test_refusals(self):
        self.assertNotEqual(self.run_release("publish")[0].returncode, 0)
        self.sha = "0" * 40
        self.assertIn("not at", self.run_release("plan")[0].stderr)


class Deliver(FakeGh):
    """release/deliver.sh: the deploy branch gets the compose pinned by digest and a `.env.example` without secret
    (never a file named `.env`, which the push rules of a private repository refuse), once."""

    def setUp(self):
        super().setUp()
        self.files = os.path.join(self.tmp, "files")
        write(self.files, {"docker-compose.yml": "services:\n  app:\n    image: ghcr.io/bowler-hats/app:1.2.0@%s\n" % DIGEST,
                           "env.example": "# app stack: values\n# PORT=8080\n# IMAGE_APP=\n# TOKEN_1=\n"})

    def deliver(self, version="v1.2.0", **extra):
        env = self.env(GITLEAKS=self.gitleaks, GITLEAKS_NO_IGNORE=self.noignore, KEEP_COMMENTED="IMAGE_APP",
                       PYTHON=os.environ.get("PYTHON", sys.executable), **extra)
        return sh(self.tmp, "bash", os.path.join(RELEASE, "deliver.sh"), self.files, version, env=env, check=False)

    def branch_files(self):
        st = self.get_state()
        tree = st["trees"][st["commits"][st["refs"]["heads/deploy"]]["tree"]]
        return {e["path"]: st["blobs"][e["sha"]] for e in tree}

    def test_first_write_then_nothing(self):
        r = self.deliver()
        self.assertEqual(r.returncode, 0, r.stderr)
        files = self.branch_files()
        self.assertEqual(sorted(files), [".env.example", "README.md", "docker-compose.yml"])
        self.assertIn("PORT=8080\n", files[".env.example"])
        self.assertIn("# IMAGE_APP=\n", files[".env.example"])
        self.assertIn("TOKEN_1=\n", files[".env.example"])
        self.assertIn("Additional env file", files["README.md"])
        self.assertIn("# example v1.2.0, as deployed", files["README.md"])
        first = self.get_state()["refs"]["heads/deploy"]
        r = self.deliver()
        self.assertIn("already holds v1.2.0", r.stdout)
        self.assertEqual(self.get_state()["refs"]["heads/deploy"], first)

    def test_next_version_fast_forwards(self):
        self.deliver()
        first = self.get_state()["refs"]["heads/deploy"]
        write(self.files, {"docker-compose.yml": "services:\n  app:\n    image: ghcr.io/bowler-hats/app:1.3.0@sha256:%s\n"
                           % ("c" * 64)})
        self.assertEqual(self.deliver().returncode, 0)
        st = self.get_state()
        self.assertEqual(st["commits"][st["refs"]["heads/deploy"]]["parents"], [first])

    def test_commit_marked_before_the_branch_moves(self):
        """The rule on a deploy branch wants the check `delivered` on the commit at the moment the branch moves to it."""
        for version in ("v1.2.0", "v1.3.0"):                                            # the branch created, then moved
            write(self.files, {"env.example": "# app stack: %s\n" % version})
            r = self.deliver(version, GITHUB_RUN_ID="42")
            self.assertEqual(r.returncode, 0, r.stderr)
            st = self.get_state()
            self.assertEqual(st["checks"][st["refs"]["heads/deploy"]], [["delivered", "completed", "success", "42"]])
        with open(self.log) as f:
            routes = [next(a for a in json.loads(line)["args"] if a.startswith("repos/")).split("/", 3)[-1] for line in f]
        moves = [i for i, route in enumerate(routes) if route.startswith("git/refs")]
        self.assertEqual([routes[i - 1] for i in moves], ["check-runs"] * 2)

    def test_commit_not_marked_moves_nothing(self):
        self.deliver()
        st = self.get_state()
        st["checks_refused"] = True
        self.set_state(st)
        write(self.files, {"env.example": "# app stack: next\n"})
        r = self.deliver("v1.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("'delivered' was not written", r.stderr)
        self.assertEqual(self.get_state()["refs"], st["refs"])

    def test_mark_read_late_is_tried_again(self):
        """GitHub may refuse the move for a moment after the mark is written; a lasting refusal still fails."""
        slow = os.path.join(self.tmp, "slept")
        sleep = os.path.join(self.tmp, "bin", "sleep")
        write(os.path.join(self.tmp, "bin"), {"sleep": '#!/bin/sh\necho "$1" >> "%s"\n' % slow})
        os.chmod(sleep, 0o755)
        for version, refused, code in (("v1.2.0", 1, 0), ("v1.3.0", 2, 0), ("v1.4.0", 5, 1)):   # created, moved, never
            st = self.get_state()
            before = dict(st.get("refs", {}))
            st["moves_refused"] = refused
            self.set_state(st)
            write(self.files, {"env.example": "# app stack: %s\n" % version})
            r = self.deliver(version)
            self.assertEqual(r.returncode, code, r.stderr)
            self.assertEqual(self.get_state().get("refs", {}) != before, code == 0)
        self.assertIn("could not be moved", r.stderr)
        with open(slow) as f:
            self.assertEqual(f.read().split(), ["0", "1"] + ["0", "1", "2"] + ["0", "1", "2", "4", "8"])

    def test_older_version_refused(self):
        self.deliver("v1.10.0")
        held = self.get_state()["refs"]
        write(self.files, {"env.example": "# app stack: other\n"})
        r = self.deliver("v1.9.9")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("deploy holds v1.10.0, newer than v1.9.9", r.stderr)
        self.assertEqual(self.get_state()["refs"], held)
        self.assertEqual(self.deliver("v1.10.0").returncode, 0)                          # the same version, repaired
        self.assertNotEqual(self.get_state()["refs"], held)
        st = self.get_state()
        st["commits"][st["refs"]["heads/deploy"]]["message"] = "By hand"                 # no version to compare
        self.set_state(st)
        self.assertEqual(self.deliver("v1.9.9").returncode, 0)

    def test_image_not_pinned(self):
        write(self.files, {"docker-compose.yml": "services:\n  app:\n    image: ghcr.io/bowler-hats/app:1.2.0\n"})
        r = self.deliver()
        self.assertIn("not pinned by digest", r.stderr)
        self.assertNotIn("refs", self.get_state())

    def test_secret_value(self):
        write(self.files, {"env.example": "# app stack\n# TOKEN_1=abc\n"})
        self.assertIn("looks like a secret", self.deliver().stderr)
        self.assertNotIn("refs", self.get_state())

    def test_gitleaks_finding_or_missing(self):
        if not self.gitleaks.startswith(self.bin):
            write(self.files, {"env.example": "# app stack\n# NOTE=ghp_%s\n" % ("A1b2C3d4E5" * 4)[:36]})
            r = self.deliver()
        else:
            r = self.deliver(FAKE_GITLEAKS_EXIT="1")
        self.assertIn("gitleaks found a secret", r.stderr)
        self.assertNotIn("refs", self.get_state())
        self.gitleaks = ""
        self.assertIn("GITLEAKS is not set", self.deliver().stderr)

    def test_env_example_link_refused(self):
        secret = os.path.join(self.tmp, "environ")
        write(self.tmp, {"environ": "GH_TOKEN=x\n"})
        os.remove(os.path.join(self.files, "env.example"))
        os.symlink(secret, os.path.join(self.files, "env.example"))
        self.assertIn("env.example is not a regular file", self.deliver().stderr)
        self.assertNotIn("refs", self.get_state())

    def test_branch_name_refused(self):
        self.assertIn("refused", self.deliver(DEPLOY_BRANCH="../main").stderr)
        self.assertIn("cannot be the default branch", self.deliver(DEPLOY_BRANCH="main").stderr)
        self.assertNotIn("refs", self.get_state())

    def test_compose_read_as_yaml(self):
        """Flow style, a build, an include: the compose is read as YAML, not line by line."""
        for text in ("services: {app: {image: 'ghcr.io/bowler-hats/app:latest'}}\n",
                     "services:\n  app:\n    build: .\n    image: ghcr.io/bowler-hats/app:1.2.0@%s\n" % DIGEST,
                     "include: [other.yml]\nservices:\n  app:\n    image: ghcr.io/bowler-hats/app:1.2.0@%s\n" % DIGEST,
                     "services:\n  app:\n    image: >-\n      ghcr.io/bowler-hats/app:latest\n"):
            with self.subTest(text=text):
                write(self.files, {"docker-compose.yml": text})
                self.assertIn("not pinned by digest, or more", self.deliver().stderr)
                self.assertNotIn("refs", self.get_state())
        write(self.files, {"docker-compose.yml": "services: {app: {image: 'ghcr.io/bowler-hats/app:1.2.0@%s'}}\n"
                           % DIGEST})
        self.assertEqual(self.deliver().returncode, 0)

    PROFILE = '{"defaultAction": "SCMP_ACT_ERRNO"}\n'

    def seccomp(self, option="seccomp=./chromium.json", profile=PROFILE, top=""):
        image = "ghcr.io/bowler-hats/app:1.2.0@%s" % DIGEST
        write(self.files, {"docker-compose.yml": "%s# the browser's own\nservices:\n  app:\n    image: %s\n    security_opt:\n"
                           "      - no-new-privileges:true\n      - %s\n" % (top, image, option)})
        if profile is not None:
            write(self.files, {"chromium.json": profile})

    def refused(self, why):
        r = self.deliver()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(why, r.stderr)
        self.assertNotIn("refs", self.get_state())
        self.assertNotIn("blobs", self.get_state())

    def test_seccomp_profile_delivered_under_its_digest(self):
        for option in ("seccomp=./chromium.json", "seccomp:chromium.json", "'seccomp=chromium.json'"):
            with self.subTest(option=option):
                self.seccomp(option)
                write(self.files, {"install.sh": "echo\n", "other.json": self.PROFILE})
                r = self.deliver()
                self.assertEqual(r.returncode, 0, r.stderr)
                files = self.branch_files()
                name = "chromium-%s.json" % hashlib.sha256(self.PROFILE.encode()).hexdigest()[:12]
                self.assertEqual(sorted(files), [".env.example", "README.md", name, "docker-compose.yml"])
                self.assertEqual(files[name], self.PROFILE)
                with open(os.path.join(self.files, "docker-compose.yml"), encoding="utf-8") as f:
                    given = f.read()
                self.assertEqual(files["docker-compose.yml"].replace("./" + name, "NAME"),
                                 re.sub(r"(seccomp[=:])(\./)?chromium\.json", r"\1NAME", given))
                self.assertIn(name, files["README.md"])
                self.assertIn("does not name it: 'install.sh', 'other.json'", r.stderr)
        before = files["docker-compose.yml"]
        self.seccomp("'seccomp=chromium.json'", profile='{"defaultAction": "SCMP_ACT_ALLOW"}\n')
        self.assertEqual(self.deliver().returncode, 0)
        self.assertNotEqual(self.branch_files()["docker-compose.yml"], before)          # so Compose recreates the service
        self.assertNotIn(name, self.branch_files())

    def test_seccomp_profile_shared_through_an_anchor(self):
        top = "x-common: &common\n  security_opt: ['seccomp=./chromium.json']\n"
        self.seccomp(top=top)
        with open(os.path.join(self.files, "docker-compose.yml"), "a", encoding="utf-8") as f:
            f.write("  two:\n    <<: *common\n    image: ghcr.io/bowler-hats/app:1.2.0@%s\n" % DIGEST)
        self.assertEqual(self.deliver().returncode, 0)
        self.assertNotIn("./chromium.json", self.branch_files()["docker-compose.yml"])

    def test_seccomp_only_security_opt_is_changed(self):
        for line in ("    labels: {x: 'seccomp=./chromium.json'}\n", "    command: run seccomp=./chromium.json\n"):
            with self.subTest(line=line):
                self.seccomp()
                with open(os.path.join(self.files, "docker-compose.yml"), "a", encoding="utf-8") as f:
                    f.write(line)
                self.refused("write `seccomp=./name.json` plainly")

    def test_seccomp_one_name_holds_the_other(self):
        self.seccomp("seccomp=./a.json\n      - seccomp=./a.json.json", profile=None)
        write(self.files, {"a.json": self.PROFILE, "a.json.json": '{"defaultAction": "SCMP_ACT_KILL"}\n'})
        self.assertEqual(self.deliver().returncode, 0)
        files = self.branch_files()
        named = re.findall(r"seccomp=\./(\S+)", files["docker-compose.yml"])
        self.assertEqual([files[n] for n in named], [self.PROFILE, '{"defaultAction": "SCMP_ACT_KILL"}\n'])

    def test_security_opt_without_a_profile(self):
        for option in ("no-new-privileges:${N:-true}", "apparmor=${X:-docker-default}", "seccomp=builtin", "seccomp:unconfined"):
            with self.subTest(option=option):
                self.seccomp(option, profile=None)
                self.assertEqual(self.deliver().returncode, 0)
                with open(os.path.join(self.files, "docker-compose.yml"), encoding="utf-8") as f:
                    self.assertEqual(self.branch_files()["docker-compose.yml"], f.read())

    def test_security_opt_that_compose_refuses(self):
        self.seccomp("seccomp: ./chromium.json")
        self.refused("is not text")
        self.seccomp("x\n    init: true")
        with open(os.path.join(self.files, "docker-compose.yml"), "a", encoding="utf-8") as f:
            f.write("  two: {image: 'ghcr.io/bowler-hats/app:1.2.0@%s', security_opt: 'seccomp=./chromium.json'}\n" % DIGEST)
        self.refused("is not a list")

    def test_seccomp_path_refused(self):
        for option in ("seccomp=../chromium.json", "seccomp=/etc/chromium.json", "seccomp=sub/chromium.json",
                       "seccomp=./.chromium.json", "seccomp=chromium.conf", "seccomp="):
            with self.subTest(option=option):
                self.seccomp(option)
                self.refused("not a .json file next to the compose")
        for option in ("seccomp=${P}", "seccomp=${P:-./chromium.json}", "${OPT}"):
            with self.subTest(option=option):
                self.seccomp(option)
                self.refused("a variable in security_opt")

    def test_seccomp_file_refused(self):
        self.seccomp(profile=None)
        self.refused("is not in the artifact")
        for profile, why in (("{}", "no defaultAction"), ('{"defaultAction": ""}', "no defaultAction"), ("[]", "no defaultAction"), ("defaultAction", "not JSON"),
                             ('{"defaultAction": "x", "a": "%s"}' % ("a" * 262144), "is over")):
            with self.subTest(why=why):
                self.seccomp(profile=profile)
                self.refused(why)
        os.remove(os.path.join(self.files, "chromium.json"))
        write(self.tmp, {"outside.json": self.PROFILE})
        os.symlink(os.path.join(self.tmp, "outside.json"), os.path.join(self.files, "chromium.json"))
        self.refused("is not a regular file")

    def test_seccomp_name_that_cannot_be_changed_in_place(self):
        self.seccomp('"seccomp=./chromium\\x2ejson"')
        self.refused("write `seccomp=./name.json` plainly")


class Dotenv(unittest.TestCase):
    def test_values_header_and_kept(self):
        text = "# app stack: values\n# A=1\n# IMAGE_X=foo\nB=2\n"
        self.assertEqual(dotenv.dotenv(text, {"IMAGE_X"}, "Deploy branch.\nSecond line."),
                         "# Deploy branch.\n# Second line.\nA=1\n# IMAGE_X=foo\nB=2\n")
        self.assertEqual(dotenv.dotenv("A=1\n", (), "Head"), "# Head\nA=1\n")

    def test_secret_names(self):
        for line in ("# GH_TOKEN=x", "# DB_PASSWORD='p'", "# PAT_1=x", "# API_KEY=x", "PRIVATE_PEM=x", "# APIKEY=x",
                     "# DB_PASS=x", "# AUTH=x", "# BASIC_AUTH=u:p", "# SESSION_COOKIE=x", "# PASSWORD_SALT=x",
                     "api_token=x", "export TOKEN=x", "  TOKEN=x", "TOKEN = x", "# JWT=x",
                     "# DATABASE_URL=postgres://app:pw@db/app"):
            with self.subTest(line=line):
                self.assertRaises(ValueError, dotenv.dotenv, line + "\n")
        for line in ("# GH_TOKEN=", "# KEYBOARD=fr", "# PATH_X=/a", "# MONKEY=1", "# AUTH_ENABLED=true",
                     "# PASSIVE=1", "# URL=https://example.com/a:b", "# DATABASE_URL=postgres://db/app"):
            with self.subTest(line=line):
                dotenv.dotenv(line + "\n")

    def test_switches_are_not_secrets(self):
        """A 0/1 or true/false switch next to a secret's name is a value; anything else, however close, is not."""
        for line in ("# AUTH_DESACTIVEE=0", "# SOMETHING_AUTH_ENABLED=1", "AUTH_ENABLED='1'", '# AUTH_ON="0"',
                     "# AUTH_ENABLED=TRUE", "# API_KEY_REQUIRED=off", "# MDP_OBLIGATOIRE=1"):
            with self.subTest(line=line):
                dotenv.dotenv(line + "\n")
        for line in ("# AUTH=01", "# AUTH=10", "# AUTH=-1", "# AUTH=1.0", "# AUTH=2", "# API_KEY=0x1",
                     "# TOKEN=1a", "# PASSWORD=0000", "# AUTH=truex", "# MDP=00"):
            with self.subTest(line=line):
                self.assertRaises(ValueError, dotenv.dotenv, line + "\n")

    def test_french_secret_names(self):
        for line in ("# SMTP_MOT_DE_PASSE=x", "# MOTDEPASSE=x", "# MOT_DEPASSE=x", "# PHRASE_DE_PASSE=x", "# MDP=x",
                     "# DB_MDP=x", "# JETON=x", "# API_JETON=x", "# JETONAPI=x", "# CLE=x", "# CLE_API=x", "# CLEF=x",
                     "# API_CLES=x", "# PHRASE_SECRETE=x", "# SEL=x", "# MDP_SEL=x", "# CLE_PRIVEE=x", "# PRIVEE=x",
                     "# CLEFS=x", "# CLE2=x", "# SMTP_MDP2=x", "# MDPS=x", "# PRIVEES=x", "# MOTSDEPASSE=x",
                     "# API_KEYS=x", "# KEY2=x", "# PASS2=x", "# DB_PAT2=x", "# SMTP_PASSES=x", "PASSWORD: x"):
            with self.subTest(line=line):
                self.assertRaises(ValueError, dotenv.dotenv, line + "\n")
        for line in ("# SMTP_MOT_DE_PASSE=", "# MDP=", "# CYCLE=long", "# CLEAN_UP=daily", "# SELECTION=a",
                     "# PASSERELLE=gw", "# CMDPATH=/bin", "# DEPASSEMENT=5", "# UNCLE=x", "# PATH_PREFIX=/x",
                     "# KEYBOARD=fr", "# PASSIVE=1", "# PATTERN=a"):
            with self.subTest(line=line):
                dotenv.dotenv(line + "\n")


    def test_value_past_its_line(self):
        """Compose reads an open quote or a trailing backslash on the next lines, which the check would not see."""
        for text in ('PASSWORD="\nhunter2-real"\n', 'TOKEN="1\nabc"\n', "# KEY='\nabc'\n", "X=abc\\\nTOKEN=x\n",
                     'X="a\n', 'NOTE="x\\"\npostgres://u:pw@h"\n', "X='a\\'b'\n"):
            with self.subTest(text=text):
                self.assertRaises(ValueError, dotenv.dotenv, text)
        for text in ('X="a b" # comment\n', "X='v'\n", "PASSWORD=\n", 'X=""\n', "X=a=b\n"):
            with self.subTest(text=text):
                dotenv.dotenv(text)


class Trivy(unittest.TestCase):
    def test_image_pinned_by_digest(self):
        r = sh(ROOT, "bash", os.path.join(RELEASE, "trivy.sh"), "x", env={"TRIVY_IMAGE": "aquasec/trivy:0.77.0"},
               check=False)
        self.assertIn("not pinned by digest", r.stderr)

    def test_policy_stays_in_the_repository(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        target = os.path.join(tmp, "target")
        write(target, {"ok.rego": "package trivy\n"})
        os.symlink("/etc/hostname", os.path.join(target, "link.rego"))
        write(tmp, {"outside.rego": "package trivy\n"})
        env = {"TRIVY_IMAGE": "aquasec/trivy:0.77.0@" + DIGEST, "TRIVY_ROOT": target}
        for policy, why in (("target/link.rego", "not a regular file"), ("outside.rego", "outside the repository"),
                            ("target/none.rego", "missing")):
            with self.subTest(policy=policy):
                r = sh(tmp, "bash", os.path.join(RELEASE, "trivy.sh"), env=dict(env, TRIVY_IGNORE=policy), check=False)
                self.assertIn(why, r.stderr)

    def test_paths_of_the_calling_repository(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        target = os.path.join(tmp, "target")
        write(target, {"app/Dockerfile": "FROM scratch\n", "trivy.rego": "package trivy\n"})
        os.symlink("/", os.path.join(target, "root"))
        paths = os.path.join(RELEASE, "paths.sh")
        self.assertEqual(sh(tmp, "bash", paths, "target", ".", "app/Dockerfile", "", "trivy.rego",
                            check=False).returncode, 0)
        for p, why in (("root", "leads outside"), ("app/../..", "climbs out"), ("/etc", "absolute"),
                       ("root/etc/passwd", "leads outside"), ("a b", "letters, digits"), ("none", "does not exist")):
            with self.subTest(path=p):
                self.assertIn(why, sh(tmp, "bash", paths, "target", p, check=False).stderr)

    def test_same_trivy_in_every_image_workflow(self):
        pins = set()
        for name in ("image-build.yml", "image.yml", "image-scan.yml"):
            with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
                pins |= set(re.findall(r"\n  TRIVY_IMAGE: (aquasec/trivy:[\d.]+@sha256:[0-9a-f]{64})\n", f.read()))
        self.assertEqual(len(pins), 1, pins)

    def test_renovate_follows_the_pins_of_workflows_and_changie(self):
        """Every image pinned in a workflow variable is read by the shared preset, changie by renovate.json (GH-132),
        each in its files and at its source; what they raise stays out of the automatic weekly merge."""
        def read(path):
            with open(os.path.join(ROOT, path), encoding="utf-8") as f:
                return f.read()

        def manager(config, start):
            found, = [m for m in json.loads(read(config))["customManagers"] if m["description"].startswith(start)]
            files, = found["managerFilePatterns"]
            string, = found["matchStrings"]
            return files.strip("/"), string.replace("(?<", "(?P<"), found["datasourceTemplate"]

        files, image, source = manager("renovate-config.json", "An image pinned in a variable of a workflow")
        self.assertEqual(source, "docker")
        names = set()
        for name in sorted(os.listdir(WORKFLOWS)):
            text = read(".github/workflows/" + name)
            self.assertRegex(".github/workflows/" + name, files)
            found = [m.group("depName", "currentValue", "currentDigest") for m in re.finditer(image, text)]
            self.assertEqual(["%s:%s@%s" % pin for pin in found], re.findall(r"(?m)^ *\w*IMAGE: (?!\$)(.+)$", text), name)
            names |= {pin[0] for pin in found}
        self.assertEqual(names, {"aquasec/trivy", "docker.io/tonistiigi/binfmt", "docker.io/renovate/renovate"})
        files, changie, source = manager("renovate.json", "changie")
        self.assertEqual(source, "github-releases")
        for path in ("tools/changie.sh", "kit/template/tools/changie.sh"):
            self.assertRegex(path, files)
            self.assertEqual(re.findall(changie, read(path)), re.findall(r"(?m)^VERSION=(\d+\.\d+\.\d+)$", read(path)))
            self.assertEqual(len(re.findall(changie, read(path))), 1)
        rules = json.loads(read("renovate.json"))["packageRules"]
        for group, key, value in (("workflow images", "matchFileNames", ".github/workflows/**"),
                                  ("changie", "matchPackageNames", "miniscruff/changie")):
            rule, = [r for r in rules if r.get("groupName") == group]
            self.assertEqual((rule[key], rule["automerge"]), ([value], False))
        scheme, = [r["versioning"] for r in rules if "versioning" in r]
        tag, = set(re.findall(r"tonistiigi/binfmt:([^@\s]+)@", read(".github/workflows/image.yml")))
        self.assertRegex(tag, scheme[len("regex:"):].replace("(?<", "(?P<"))


import moving_tags  # noqa: E402


class MovingTags(unittest.TestCase):
    """The moving tags of a new version: each only when the version is the highest of its scope, no `0`."""

    TAGS = ["0.9.1", "1.2.0", "1.2.3", "1.10.0", "2.0.0", "2.1.4", "sha256-" + "a" * 64, "latest", "2", "2.1",
            "01.2.3", "1.2"]

    def test_plan(self):
        for version, tags, want in (
                ("2.1.5", self.TAGS, ["latest", "2", "2.1"]),     # the newest version takes all three
                ("2.2.0", self.TAGS, ["latest", "2", "2.2"]),     # a new minor line
                ("3.0.0", self.TAGS, ["latest", "3", "3.0"]),     # a new major line
                ("1.2.4", self.TAGS, ["1.2"]),                     # a fix of an older line: only its own X.Y
                ("1.10.1", self.TAGS, ["1", "1.10"]),             # 1.10 > 1.2: numbers, not text
                ("1.3.0", self.TAGS, ["1.3"]),                     # below 1.10.0: neither `1` nor `latest`
                ("1.2.1", self.TAGS, []),                          # a late version, under 1.2.3: nothing moves
                ("0.9.2", self.TAGS, ["0.9"]),                     # 0.x: never `0`
                ("0.1.0", [], ["latest", "0.1"]),                  # the first version of a 0.x image
                ("1.0.0", [], ["latest", "1", "1.0"]),
                ("1.0.0", ["1.0.0"], ["latest", "1", "1.0"]),      # the new version already listed
                ("10.0.0", ["9.99.99"], ["latest", "10", "10.0"])):
            with self.subTest(version=version, tags=len(tags)):
                self.assertEqual(moving_tags.plan(version, tags), want)
        for bad in ("1.2", "v1.2.3", "01.2.3", "1.2.3-rc.1", ""):
            with self.subTest(version=bad), self.assertRaises(ValueError):
                moving_tags.plan(bad, self.TAGS)

    def test_never_backward(self):
        """Whatever order versions arrive in, each tag ends on the highest version of its scope."""
        import itertools
        versions = ["0.1.0", "0.2.0", "0.2.1", "1.0.0", "1.0.1", "1.1.0", "2.0.0"]
        for order in itertools.permutations(versions):
            published, moving = [], {}
            for v in order:
                published.append(v)
                for t in moving_tags.plan(v, published):
                    moving[t] = v
            with self.subTest(order=order):
                self.assertEqual(moving, {"latest": "2.0.0", "2": "2.0.0", "2.0": "2.0.0", "1": "1.1.0",
                                          "1.1": "1.1.0", "1.0": "1.0.1", "0.2": "0.2.1", "0.1": "0.1.0"})

    def test_next_page(self):
        host = "ghcr.io"
        self.assertEqual(moving_tags.next_page('</v2/o/i/tags/list?last=1.3.6&n=3>; rel="next"', host),
                         "https://ghcr.io/v2/o/i/tags/list?last=1.3.6&n=3")
        for link in (None, "", '</v2/o/i/tags/list?last=1>; rel="prev"'):
            self.assertIsNone(moving_tags.next_page(link, host))
        for link in ('<https://evil.example/v2/o/i/tags/list>; rel="next"', '<//evil.example/v2/x>; rel="next"',
                     '</token?x=1>; rel="next"'):
            with self.subTest(link=link), self.assertRaises(ValueError):
                moving_tags.next_page(link, host)

    def test_registry_tags(self):
        """Token endpoint with the job's token, then every page of `tags/list` with the bearer it gave."""
        import base64
        import io
        seen = []

        class Answer(io.BytesIO):
            def __init__(self, body, link=None):
                super().__init__(json.dumps(body).encode())
                self.headers = {"Link": link} if link else {}

        pages = {"https://ghcr.io/v2/o/i/tags/list?n=1000": ({"tags": ["1.0.0", "1.1.0"]},
                                                             '</v2/o/i/tags/list?last=1.1.0&n=1000>; rel="next"'),
                 "https://ghcr.io/v2/o/i/tags/list?last=1.1.0&n=1000": ({"tags": ["2.0.0"]}, None)}

        def opener(req, timeout):
            seen.append((req.full_url, req.get_header("Authorization")))
            if req.full_url.startswith("https://ghcr.io/token?"):
                return Answer({"token": "bearer-1"})
            return Answer(*pages[req.full_url])

        self.assertEqual(moving_tags.registry_tags("ghcr.io/o/i", "bot", "tok", opener),
                         ["1.0.0", "1.1.0", "2.0.0"])
        self.assertEqual(seen[0], ("https://ghcr.io/token?scope=repository%3Ao%2Fi%3Apull&service=ghcr.io",
                                   "Basic " + base64.b64encode(b"bot:tok").decode()))
        self.assertEqual([a for _, a in seen[1:]], ["Bearer bearer-1"] * 2)

    def test_arguments(self):
        for args in (["ghcr.io/o"], ["ghcr.io/o/i", "1.0.0", "x"], ["docker.io/o/i", "1.0.0"],
                     ["ghcr.io/o/I", "1.0.0"], ["ghcr.io/o/i/j", "1.0.0"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                moving_tags.main(["moving_tags.py"] + args)

    def test_attestation_of_public_repositories_only(self):
        """A private repository has no attestation below Enterprise Cloud: the job is skipped there, and no other is;
        the image keeps its SBOM and its provenance whatever the visibility. The job that signs is always GitHub's, takes
        only what `publish` pushed, and runs no script but its own check of its source."""
        parts = jobs(read("image.yml"))
        attest = parts["attest"]
        self.assertIn("    needs: publish\n    if: ${{ !github.event.repository.private }}\n    runs-on: ubuntu-26.04\n",
                      attest)
        self.assertIn("uses: actions/attest-build-provenance@", attest)
        self.assertIn("subject-name: ${{ needs.publish.outputs.tagged }}\n", attest)
        self.assertIn("subject-digest: ${{ needs.publish.outputs.digest }}\n", attest)
        self.assertNotRegex(attest, r"actions/checkout@|download-artifact@|\.common|inputs\.")
        steps = re.findall(r"(?m)^      - (.*)$", attest)
        self.assertEqual([re.sub(r"@.*", "", x) for x in steps],
                         ["name: Source of this workflow", "uses: docker/login-action",
                          "name: Attest the provenance of the digest"])
        self.assertEqual(len(re.findall(r"(?m)^\s*(?:- )?run:", attest)), 1)
        self.assertIn("      tagged: ${{ steps.name.outputs.ref }}\n", parts["publish"])
        self.assertIn("retention-days: 3 ", parts["build"])
        for name in ("build", "publish"):
            self.assertNotIn("repository.private", parts[name].split("\n    steps:\n", 1)[1])
            self.assertNotIn("attest-build-provenance", parts[name])
        built = text_of(os.path.join(RELEASE, "platforms.sh"))
        self.assertIn('--provenance "mode=max,builder-id=$builder" --sbom=true', built)

    def test_step(self):
        """The step of image.yml: the tags the script prints, all at once on the digest, each read back."""
        body = jobs(read("image.yml"))["publish"]
        steps = re.findall(r"(?m)^      - (?:name: )?(.*)$", body)
        self.assertEqual(steps[-3:-1], ["Publish the scanned image, digest unchanged", "Moving tags on the published digest"])
        script = step_run(body, "Moving tags on the published digest")
        digest = "sha256:" + "c" * 64
        for printed, held, ok, want in (("latest\n2\n2.1", digest, True, "--tag ghcr.io/o/i:latest --tag ghcr.io/o/i:2"
                                         " --tag ghcr.io/o/i:2.1 ghcr.io/o/i@" + digest),
                                        ("", digest, True, None),
                                        ("2.1", "sha256:" + "d" * 64, False, "--tag ghcr.io/o/i:2.1"),
                                        ("FAIL", digest, False, None)):
            with self.subTest(printed=printed, held=held), tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, ".common", "release"))
                with open(os.path.join(d, ".common", "release", "moving_tags.py"), "w") as f:
                    f.write("import sys\nout = %r\nsys.exit(1) if out == 'FAIL' else print(out)\n" % printed)
                bin_dir = os.path.join(d, "bin")
                os.makedirs(bin_dir)
                with open(os.path.join(bin_dir, "docker"), "w") as f:
                    f.write('#!/bin/bash\necho "$*" >> "%s/docker.log"\n'
                            '[[ $3 == inspect ]] && echo \'{"digest": "%s"}\'\nexit 0\n' % (d, held))
                os.chmod(os.path.join(bin_dir, "docker"), 0o755)
                env = {**os.environ, "PATH": bin_dir + os.pathsep + os.environ["PATH"], "NAME": "ghcr.io/o/i",
                       "VERSION": "v2.1.5", "DIGEST": digest, "GITHUB_STEP_SUMMARY": os.path.join(d, "summary")}
                r = subprocess.run(["bash", "-e", "-c", script], cwd=d, env=env, capture_output=True, text=True)
                self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
                log = os.path.join(d, "docker.log")
                calls = text_of(log).splitlines() if os.path.exists(log) else []
                if want:
                    self.assertTrue(calls[0].startswith("buildx imagetools create --prefer-index=false "), calls)
                    self.assertIn(want, calls[0])
                else:
                    self.assertEqual(calls, [])
                if ok:
                    self.assertEqual(len(calls), 1 + len(printed.split()) if printed else 0)
                    self.assertIn("Moving tags of 2.1.5: ", text_of(os.path.join(d, "summary")))


FAKE_DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$DOCKER_LOG"
case "$1 $2 $3" in
  "buildx build "*)
    dest=$(grep -o 'dest=[^ ]*' <<<"$*"); dest=${dest#dest=}
    mkdir -p "$dest/blobs/sha256"; echo '{}' > "$dest/oci-layout"
    index=$(sha256sum < "$FAKE_INDEX"); index=${index%% *}
    cp "$FAKE_INDEX" "$dest/blobs/sha256/$index"
    printf '{"manifests":[{"digest":"sha256:%s"}]}' "$index" > "$dest/index.json" ;;
  "buildx imagetools inspect")
    [ -s "$FAKE_REGISTRY" ] || { echo "ERROR: ${FAKE_ABSENT:-$4: not found}" >&2; exit 1; }
    printf '{"digest":"%s"}' "$(cat "$FAKE_REGISTRY")" ;;
  save*) : > "$3" ;;
  run*)   # Trivy: finds a critical vulnerability in the image FAKE_CRITICAL names
    if [[ -n ${FAKE_CRITICAL:-} && $* == *"/$FAKE_CRITICAL:/image:ro"* && $* == *"--exit-code 1"* ]]; then exit 1; fi ;;
esac
"""
FAKE_SKOPEO = """#!/usr/bin/env bash
printf 'skopeo %s\\n' "$*" >> "$DOCKER_LOG"
printf '%s' "${FAKE_PUSHED:-$DIGEST}" > "$FAKE_REGISTRY"
"""


class Images(unittest.TestCase):
    """platforms.sh and push-layout.sh with a fake docker and a fake skopeo: one build of every platform, each one
    scanned from it, and that build published as it is."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        images = [{"digest": "sha256:" + c * 64, "platform": {"os": "linux", "architecture": arch}}
                  for c, arch in (("1", "amd64"), ("2", "arm64"))]
        images += [{"digest": "sha256:" + "3" * 64, "platform": {"os": "unknown", "architecture": "unknown"},
                    "annotations": {"vnd.docker.reference.type": "attestation-manifest"}}]
        write(self.tmp, {"bin/docker": FAKE_DOCKER, "bin/skopeo": FAKE_SKOPEO,
                         "index": json.dumps({"manifests": images})})
        for name in ("docker", "skopeo"):
            os.chmod(os.path.join(self.tmp, "bin", name), 0o755)
        self.built = "sha256:" + hashlib.sha256(text_of(os.path.join(self.tmp, "index")).encode()).hexdigest()
        self.layout = os.path.join(self.tmp, "image")
        self.registry = os.path.join(self.tmp, "registry")

    def run_it(self, script, *args, **env):
        log = os.path.join(self.tmp, "log")
        write(self.tmp, {"log": ""})
        env = {"PATH": os.path.join(self.tmp, "bin") + os.pathsep + os.environ["PATH"], "DOCKER_LOG": log,
               "FAKE_INDEX": os.path.join(self.tmp, "index"), "FAKE_REGISTRY": self.registry, "LAYOUT": self.layout,
               "TRIVY_IMAGE": "aquasec/trivy:0.77.0@" + DIGEST, "GITHUB_OUTPUT": os.path.join(self.tmp, "out"),
               "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "7",
               "GITHUB_RUN_ATTEMPT": "1", **env}
        r = sh(self.tmp, "bash", os.path.join(RELEASE, script), *args, env=env, check=False)
        return r, text_of(log).splitlines()

    def build(self, **env):
        return self.run_it("platforms.sh", "build", **{"PLATFORMS": "linux/amd64,linux/arm64", "CONTEXT": ".", **env})

    def test_one_build_of_every_platform(self):
        r, log = self.build(CONTEXT="target/app", FILE="target/app/Dockerfile", BUILD_ARGS="A=1\n  B=two words  \n\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(log, [
            "buildx build --platform linux/amd64,linux/arm64 --output type=oci,tar=false,dest=%s --provenance "
            "mode=max,builder-id=https://github.com/o/r/actions/runs/7/attempts/1 --sbom=true --file "
            "target/app/Dockerfile --build-arg A=1 --build-arg B=two words -- target/app" % self.layout])
        self.assertEqual(text_of(os.path.join(self.tmp, "out")), "digest=%s\n" % self.built)
        r, log = self.build()
        self.assertIn("already exists", r.stderr)
        self.assertEqual(log, [])

    def test_every_platform_scanned(self):
        self.build()
        r, log = self.run_it("platforms.sh", "scan", PLATFORMS="linux/amd64,linux/arm64")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(log), 4)   # two Trivy runs per platform, nothing else: no image is loaded nor saved
        for i, platform in enumerate(("linux-amd64", "linux-amd64", "linux-arm64", "linux-arm64")):
            self.assertRegex(log[i], r"^run .*-v \S+/%s:/image:ro .* --input /image " % platform)
        self.assertIn("== linux-arm64", r.stdout)
        self.assertEqual([n for n in os.listdir(self.tmp) if ".scan." in n], [], "views left behind")
        r, log = self.run_it("platforms.sh", "scan", PLATFORMS="linux/amd64")
        self.assertIn("2 images", r.stderr)
        self.assertEqual((r.returncode, log), (1, []))

    def test_a_critical_vulnerability_on_any_platform_fails(self):
        self.build()
        for platform in ("linux-amd64", "linux-arm64"):
            with self.subTest(platform=platform):
                r, log = self.run_it("platforms.sh", "scan", PLATFORMS="linux/amd64,linux/arm64", FAKE_CRITICAL=platform)
                self.assertEqual(r.returncode, 1)
                self.assertIn("critical vulnerability fixed upstream in " + platform, r.stdout)
                self.assertEqual(len(log), 4, "every platform is scanned, the failed one included")

    def test_each_view_names_one_image(self):
        """What Trivy opens for a platform is a layout whose index names that platform's manifest alone."""
        self.build()
        seen = os.path.join(self.tmp, "seen")
        write(self.tmp, {"bin/docker": """#!/usr/bin/env bash
dir=$(grep -oE '[^ ]+:/image:ro' <<<"$*"); jq -c '[.manifests[].digest]' "${dir%%%%:*}/index.json" >> %s
""" % seen})
        os.chmod(os.path.join(self.tmp, "bin", "docker"), 0o755)
        r, _ = self.run_it("platforms.sh", "scan", PLATFORMS="linux/amd64,linux/arm64")
        self.assertEqual(r.returncode, 0, r.stderr)
        one, two = '["sha256:%s"]' % ("1" * 64), '["sha256:%s"]' % ("2" * 64)
        self.assertEqual(text_of(seen).split(), [one, one, two, two])

    def test_refusals(self):
        for env, why in (({"PLATFORMS": "linux/amd64\nx"}, "refused"), ({"PLATFORMS": "linux/amd64,"}, "refused"),
                         ({"PLATFORMS": ""}, "PLATFORMS"), ({"LAYOUT": ""}, "LAYOUT"),
                         ({"BUILD_ARGS": 'A=1\n"VERSION=1,2"'}, "double quote"),
                         ({"BUILD_ARGS": "A=1\rB=2"}, "carriage return")):
            with self.subTest(env=env):
                r, log = self.build(**env)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(why, r.stderr)
                self.assertEqual(log, [])
        r, log = self.run_it("platforms.sh", "push", PLATFORMS="linux/amd64")
        self.assertEqual((r.returncode, log), (2, []))

    def publish(self, **env):
        return self.run_it("push-layout.sh", self.layout, **{"REF": "ghcr.io/o/app:1.2.0", "DIGEST": self.built, **env})

    def test_published_as_built(self):
        self.build()
        r, log = self.publish()
        self.assertEqual(r.returncode, 0, r.stderr)
        copies = [line for line in log if line.startswith("skopeo")]
        self.assertEqual(copies, ["skopeo copy --all --preserve-digests --retry-times 3 oci:%s "
                                  "docker://ghcr.io/o/app:1.2.0" % self.layout])
        r, log = self.publish()     # a new attempt of the job: already there with this digest
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse([line for line in log if line.startswith("skopeo")])

    def test_publish_refusals(self):
        self.build()
        other = "sha256:" + "b" * 64
        for env, there, why in (({"DIGEST": other}, "", "the build announced"), ({"DIGEST": ""}, "", "DIGEST"),
                                ({"DIGEST": "sha256:x"}, "", "no digest"), ({}, other, "published once"),
                                ({"FAKE_ABSENT": "503 Service Unavailable"}, "", "cannot tell")):
            with self.subTest(env=env, there=there):
                write(self.tmp, {"registry": there})
                r, log = self.publish(**env)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(why, r.stderr)
                self.assertFalse([line for line in log if line.startswith("skopeo")])
        write(self.tmp, {"registry": ""})
        blob = os.path.join(self.layout, "blobs", "sha256", self.built[7:])
        index = text_of(blob)
        write(self.tmp, {os.path.relpath(blob, self.tmp): index.replace("1" * 64, "9" * 64)})
        r, log = self.publish()     # the archive changed between the two jobs, the name of its index kept
        self.assertEqual((r.returncode, log), (1, []))
        self.assertIn("the index of the archive is not", r.stderr)
        write(self.tmp, {os.path.relpath(blob, self.tmp): index})
        r, log = self.publish(FAKE_PUSHED=other)
        self.assertEqual(r.returncode, 1)
        self.assertIn("on the registry, not", r.stderr)


def read(name):
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
        return f.read()


def jobs(text):
    """Job name -> its text, for a workflow written as these are (two-space job keys under `jobs:`)."""
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([\w-]+):\n", body)
    return dict(zip(parts[1::2], parts[2::2]))


def permissions(job):
    m = re.search(r"(?m)^    permissions:(?: \{\})?\n((?:      [\w-]+: \w+.*\n)*)", job)
    return {k: v for k, v in re.findall(r"([\w-]+): (\w+)", m.group(1))} if m else None


class Workflows(unittest.TestCase):
    """Rights per job, only the ones it needs; each job reads this repository's scripts at its own commit."""

    WANT = {"version-check.yml": {"verify": {"contents": "read"}}, "version-plan.yml": {"plan": {"contents": "read"}},
            "version.yml": {"release": {"contents": "write"}},
            "image-build.yml": {"build": {"contents": "read"}},
            "image.yml": {"build": {"contents": "read"},
                          "publish": {"contents": "read", "packages": "write"},
                          "attest": {"packages": "write", "id-token": "write", "attestations": "write"}},
            "image-scan.yml": {"scan": {"contents": "read", "packages": "read"}},
            "deliver.yml": {"deliver": {"contents": "write", "checks": "write"}}, "runner-choice.yml": {"choose": {}},
            "promote.yml": {"promote": {"contents": "write"}},
            "before-after.yml": {"before-after": {"contents": "read"}},
            "guide-site.yml": {"build": {"contents": "read"}, "publish": {"pages": "write", "id-token": "write"}}}
    # The one secret a shared workflow may receive: declared, passed explicitly by the caller, read in one step (ORG-7.8).
    SECRETS = {"runner-choice.yml": "RUNNER_STATUS_TOKEN"}

    def test_rights_per_job(self):
        for name, want in self.WANT.items():
            text = read(name)
            with self.subTest(workflow=name):
                self.assertRegex(text, r"(?m)^on:\n  workflow_call:\n")
                self.assertRegex(text, r"(?m)^permissions: \{\}$")
                self.assertNotRegex(text, r"pull_request_target|workflow_run")
                allowed = self.SECRETS.get(name)
                if allowed is None:
                    self.assertNotRegex(text, r"secrets\.|\n *secrets:")
                else:
                    self.assertEqual(re.findall(r"secrets\.(\w+)", text), [allowed])
                    self.assertNotRegex(text, r"(?i)secrets\s*\[|\(\s*secrets\s*\)")
                    self.assertEqual(re.findall(r"(?m)^    secrets:\n      (\w+):\n", text), [allowed])
                    self.assertEqual(len(re.findall(r"\n *secrets:", text)), 1)
                    self.assertNotRegex(text, r"secrets:\s*inherit")
                self.assertEqual({j: permissions(t) for j, t in jobs(text).items()}, want)

    def test_jobs_per_file(self):
        """A caller grants the rights of every job of the workflow it calls, a skipped one included: one job each, but
        for image.yml, whose job without rights builds what the second publishes and the third signs, and guide-site.yml,
        whose first job, without rights, builds the pages the second publishes."""
        for name in self.WANT:
            text = read(name)
            with self.subTest(workflow=name):
                self.assertEqual(len(jobs(text)), {"image.yml": 3, "guide-site.yml": 2}.get(name, 1))
                self.assertNotIn("inputs.mode", text)
                self.assertNotIn("check", jobs(text), "the name of the job the rulesets require (G6)")

    def test_callers_grant_what_the_called_jobs_ask(self):
        """Every call of a shared workflow, in this repository, the kit and the README, grants at least the rights of
        every job of the called file and gives only inputs it declares, all its required ones; otherwise GitHub does
        not start the run (startup failure)."""
        level = {"none": 0, "read": 1, "write": 2}
        call = r"uses: (?:\$/|bowler-hats/\.github/)\.github/workflows/([\w.-]+\.yml)"
        calls = lines = 0
        sources = [os.path.join(WORKFLOWS, f) for f in os.listdir(WORKFLOWS)]
        sources += [os.path.join(ROOT, "kit", "template", ".github", "workflows", f)
                    for f in os.listdir(os.path.join(ROOT, "kit", "template", ".github", "workflows"))]
        sources += glob.glob(os.path.join(ROOT, "kit", "image", "*", ".github", "workflows", "*.yml"))
        sources += glob.glob(os.path.join(ROOT, "kit", "private", ".github", "workflows", "*.yml"))
        sources += glob.glob(os.path.join(ROOT, "kit", "guide", "workflow", ".github", "workflows", "*.yml"))
        sources += [os.path.join(RELEASE, "README.md"), os.path.join(ROOT, "before-after", "README.md")]
        for path in sources:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            lines += len(re.findall(call, text))
            for block in re.findall(r"(?m)^  [\w-]+:\n(?:    .*\n)*", text):
                m = re.search(call, block)
                if not m:
                    continue
                calls += 1
                given = permissions(block) or {}
                p = re.search(r"permissions: \{([^}]*)\}", block)
                if p and not given:
                    given = dict(re.findall(r"([\w-]+): (\w+)", p.group(1)))
                need = {}
                for body in jobs(read(m.group(1))).values():
                    for k, v in (permissions(body) or {}).items():
                        need[k] = max(need.get(k, "none"), v, key=level.get)
                w = re.search(r"(?m)^    with: \{(.*)\}$", block)
                if w:
                    keys = set(re.findall(r"(?:^|, )([\w-]+):", w.group(1)))
                else:
                    w = re.search(r"(?m)^    with:\n((?:      .*\n)*)", block)
                    keys = set(re.findall(r"(?m)^      ([\w-]+):", w.group(1))) if w else set()
                callee = read(m.group(1))
                declared = re.search(r"(?ms)^    inputs:\n(.*?)^    (?!  )", callee)
                declared = declared.group(1) if declared else ""
                inputs = set(re.findall(r"(?m)^      ([\w-]+):\n", declared))
                required = set(re.findall(r"(?m)^      ([\w-]+):\n(?:        (?!required).*\n)*        required: true\n",
                                          declared))
                with self.subTest(file=os.path.relpath(path, ROOT), call=m.group(1)):
                    for k, v in need.items():
                        self.assertGreaterEqual(level[given.get(k, "none")], level[v], (k, given))
                    self.assertLessEqual(keys, inputs, "undeclared input")
                    self.assertLessEqual(required, keys, "required input missing")
        self.assertEqual(calls, lines, "a call outside a job block the test reads")
        self.assertGreaterEqual(calls, 10)

    def test_sources_at_their_own_commit(self):
        for name in self.WANT:
            text = read(name)
            if name in ("runner-choice.yml", "promote.yml"):
                self.assertNotIn("actions/checkout@", text, "it reads nothing of a repository, its script is inline")
                continue
            for job, body in jobs(text).items():
                if (name, job) == ("guide-site.yml", "publish"):
                    self.assertNotRegex(body, r"checkout@|download-artifact@|\.common/", "it runs nothing of a repository")
                    continue
                if job == "attest":
                    continue   # reads nothing, its only script is inline (test_attestation_of_public_repositories_only)
                with self.subTest(workflow=name, job=job):
                    self.assertIn("      - name: Scripts at the commit of this workflow\n", body)
                    own = body.split("- name: Scripts at the commit of this workflow\n", 1)[1].split("- ", 1)[0]
                    self.assertIn("repository: bowler-hats/.github\n", own)
                    self.assertIn("ref: ${{ steps.src.outputs.sha }}\n", own)
                    self.assertIn("path: .common\n", own)
                    self.assertEqual(body.count("persist-credentials: false"), body.count("actions/checkout@"))
                    for script in re.findall(r"\.common/([\w./-]+\.(?:sh|py|mjs))", body):
                        self.assertTrue(os.path.isfile(os.path.join(ROOT, script)), script)

    def test_writing_jobs_check_their_event(self):
        for name, job in (("version-plan.yml", "plan"), ("version.yml", "release"), ("image.yml", "publish"),
                          ("image.yml", "attest"), ("deliver.yml", "deliver"), ("promote.yml", "promote"),
                          ("guide-site.yml", "build")):
            body = jobs(read(name))[job]
            with self.subTest(workflow=name, job=job):
                self.assertIn('[[ $EVENT == push && $REF == "refs/heads/$DEFAULT" ]]', body)
                script = step_run(body, re.search(r"- name: (Source of this workflow[^\n]*)\n", body).group(1))
                for event, ref in (("push", "refs/heads/main"), ("push", "refs/heads/other"), ("push", "refs/tags/main"),
                                   ("pull_request", "refs/heads/main"), ("workflow_dispatch", "refs/heads/main")):
                    env = {"JOB": json.dumps({"workflow_repository": "bowler-hats/.github", "workflow_sha": "a" * 40}),
                           "EVENT": event, "REF": ref, "DEFAULT": "main", "IMAGE": "app", "VERSION": "v1.2.0", "ASSETS": "",
                           "FILES": "deploy-files", "PLATFORMS": "linux/amd64", "PRIVATE": "false", "GITHUB_OUTPUT": os.devnull}
                    r = subprocess.run(["bash", "-e", "-c", script], env={**os.environ, **env}, capture_output=True, text=True)
                    self.assertEqual(r.returncode == 0, (event, ref) == ("push", "refs/heads/main"), (event, ref, r.stdout))

    def test_a_job_that_writes_in_the_repository_runs_on_github(self):
        """contents: write is enough to merge: no input ever sends such a job to a machine of the organization."""
        found = []
        for name in self.WANT:
            for job, body in jobs(read(name)).items():
                if re.search(r"(?m)^\s+contents: write\b", body):
                    found.append(name)
                    with self.subTest(workflow=name, job=job):
                        self.assertRegex(body, r"(?m)^    runs-on: ubuntu-[\w.]+(?: #.*)?$")
        self.assertEqual(sorted(found), ["deliver.yml", "promote.yml", "version.yml"])

    def test_source_step(self):
        """The first step of each job stops unless the workflow comes from this repository, at a full commit."""
        sha = "0123456789abcdef0123456789abcdef01234567"
        cases = [({"workflow_repository": "bowler-hats/.github", "workflow_sha": sha}, 0),
                 ({"workflow_repository": "someone/.github", "workflow_sha": sha}, 1),
                 ({"workflow_repository": "bowler-hats/.github", "workflow_sha": "main"}, 1)]
        for name in self.WANT:
            for job_name, body in jobs(read(name)).items():
                if (name, job_name) == ("guide-site.yml", "publish"):
                    continue  # it reads no file: it hands over what `build` made
                title = re.search(r"- name: (Source of this workflow[^\n]*)\n", body).group(1)
                script = step_run(body, title)
                for job, want in cases:
                    env = {"JOB": json.dumps(job), "EVENT": "push", "REF": "refs/heads/main", "DEFAULT": "main",
                           "IMAGE": "app", "VERSION": "v1.2.0", "FILES": "deploy-files", "ASSETS": "",
                           "PLATFORMS": "linux/amd64,linux/arm64", "PRIVATE": "false"}
                    with self.subTest(workflow=name, step=job_name, job=job), tempfile.TemporaryDirectory() as d:
                        out = os.path.join(d, "out")
                        r = subprocess.run(["bash", "-e", "-c", script], env={**os.environ, **env, "GITHUB_OUTPUT": out},
                                           capture_output=True, text=True)
                        self.assertEqual(r.returncode != 0, bool(want), r.stdout + r.stderr)

    def test_promote_moves_prod_forward_only(self):
        """A stand-in for `gh` gives the comparisons in turn, and refuses the moves told to fail; each move is recorded."""
        text = read("promote.yml")
        self.assertNotRegex(text, r"inputs|force=true|--force|uses:")
        self.assertIn("          REPO: ${{ github.repository }}\n          SHA: ${{ github.sha }}\n", text)
        script = step_run(jobs(text)["promote"], "Branch prod")
        gh = ('#!/bin/bash\necho "$*" >> "$D/calls"\nif [[ $* == *PATCH* ]]; then [ -s "$D/refused" ] || exit 0\n'
              'sed -i 1d "$D/refused"; exit 1; fi\n[ -s "$D/states" ] || exit 1\n'
              'head -n 1 "$D/states"; sed -i 1d "$D/states"\n')
        sha = "a" * 40
        read_it = "api repos/o/r/compare/refs/heads/prod...%s --jq .status" % sha
        move_it = "api -X PATCH repos/o/r/git/refs/heads/prod -f sha=%s -F force=false --jq .object.sha" % sha
        for states, refused, code, calls in (
                ("ahead", "", 0, [read_it, move_it]), ("identical", "", 0, [read_it]), ("behind", "", 0, [read_it]),
                ("diverged", "", 1, [read_it]), ("", "", 1, [read_it]),
                ("ahead\nbehind", "x\n", 0, [read_it, move_it, read_it]),       # another run moved prod further meanwhile
                ("ahead\nahead", "x\n", 0, [read_it, move_it] * 2),
                ("ahead\nahead", "x\nx\n", 1, [read_it, move_it] * 2),          # a rule that protects prod
                ("ahead\ndiverged", "x\n", 1, [read_it, move_it, read_it])):
            with self.subTest(states=states, refused=refused), tempfile.TemporaryDirectory() as d:
                for name, content in (("gh", gh), ("states", states and states + "\n"), ("refused", refused)):
                    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                        f.write(content)
                os.chmod(os.path.join(d, "gh"), 0o755)
                env = {**os.environ, "D": d, "PATH": d + os.pathsep + os.environ["PATH"], "REPO": "o/r", "SHA": sha}
                r = subprocess.run(["bash", "-e", "-c", script], env=env, capture_output=True, text=True)
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                with open(os.path.join(d, "calls"), encoding="utf-8") as f:
                    self.assertEqual(f.read().splitlines(), calls)

    def test_an_artifact_is_taken_by_identifier_or_by_name(self):
        """A number is the identifier of one upload: whatever takes its name later in the run is not downloaded. Never both
        inputs at once, which the action refuses; an identifier the caller lost stops the job, or is refused."""
        sha = "0123456789abcdef0123456789abcdef01234567"
        job = json.dumps({"workflow_repository": "bowler-hats/.github", "workflow_sha": sha})
        for name, key, given in (("version.yml", "ASSETS", "assets"), ("deliver.yml", "FILES", "files")):
            [body] = jobs(read(name)).values()
            step = body.split("actions/download-artifact@", 1)[1].split("- name:", 1)[0]
            self.assertIn("name: ${{ steps.src.outputs.name }}\n          artifact-ids: ${{ steps.src.outputs.id }}\n", step)
            script = step_run(body, "Source of this workflow" + (", inputs" if name == "deliver.yml" else ""))
            for value, want in (("4242", ["id=4242"]), ("deploy-files", ["name=deploy-files"]), ("v2", ["name=v2"]),
                                ("4242\nid=1", None), ("1,2", None)):
                with self.subTest(workflow=name, value=value), tempfile.TemporaryDirectory() as d:
                    out = os.path.join(d, "out")
                    env = {"JOB": job, "EVENT": "push", "REF": "refs/heads/main", "DEFAULT": "main", key: value}
                    r = subprocess.run(["bash", "-e", "-c", script], env={**os.environ, **env, "GITHUB_OUTPUT": out},
                                       capture_output=True, text=True)
                    self.assertEqual(r.returncode, 1 if want is None else 0, r.stdout + r.stderr)
                    if want is not None:
                        with open(out, encoding="utf-8") as f:
                            self.assertEqual([x for x in f.read().split() if not x.startswith("sha=")], want)
            for kind in ("public", "private"):
                kit = jobs(read(os.path.join(ROOT, "kit", "image", kind, ".github", "workflows", "release.yml")))
                self.assertIn("    outputs:\n      files: ${{ steps.files.outputs.artifact-id }}\n", kit["render"])
                self.assertIn("- id: files\n        uses: actions/upload-artifact@", kit["render"])
                caller = kit["release" if given == "assets" else "deliver"]
                self.assertRegex(caller, r"needs: \[[^\]]*\brender\b")
                self.assertIn("      %s: ${{ needs.render.outputs.files%s }}" % (
                    given, " || 'missing'" if given == "assets" else ""), caller)

    def test_platforms_cannot_add_an_output(self):
        """An input written to GITHUB_OUTPUT is checked first: a newline in `platforms` would add a second `sha=`."""
        sha = "0123456789abcdef0123456789abcdef01234567"
        job = json.dumps({"workflow_repository": "bowler-hats/.github", "workflow_sha": sha})
        for job_name, body in [j for n in ("image-build.yml", "image.yml") for j in jobs(read(n)).items()]:
            if "PLATFORMS" not in body:
                continue
            script = step_run(body, "Source of this workflow, inputs")
            for platforms, ok in (("linux/amd64", True), ("linux/amd64,linux/arm64/v8", True),
                                  ("linux/amd64\nsha=%s" % ("f" * 40), False), ("", False), ("linux/amd64,", False)):
                env = {"JOB": job, "EVENT": "push", "REF": "refs/heads/main", "DEFAULT": "main", "IMAGE": "app",
                       "VERSION": "v1.2.0", "PLATFORMS": platforms}
                with self.subTest(job=job_name, platforms=platforms), tempfile.TemporaryDirectory() as d:
                    out = os.path.join(d, "out")
                    r = subprocess.run(["bash", "-e", "-c", script], env={**os.environ, **env, "GITHUB_OUTPUT": out},
                                       capture_output=True, text=True)
                    self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
                    if not ok:
                        self.assertFalse(os.path.exists(out) and "sha=" in open(out).read())

    def test_every_platform_built_and_scanned(self):
        """Both image workflows build every platform of `platforms` once, under QEMU, then scan that build."""
        for name, trivy in (("image-build.yml", "Trivy"), ("image.yml", "Trivy before publishing")):
            body = jobs(read(name))["build"]
            steps = re.findall(r"(?m)^      - (?:name: (.*)|uses: ([^@\s]+))", body)
            order = [n or u for n, u in steps]
            with self.subTest(workflow=name):
                self.assertEqual(step_run(body, trivy), "bash .common/release/platforms.sh scan")
                for title in ("Build every platform", trivy):
                    step = body.split("- name: %s\n" % title, 1)[1].split("\n      - ", 1)[0]
                    self.assertIn("PLATFORMS: ${{ inputs.platforms }}\n", step)
                    self.assertIn("LAYOUT: ${{ runner.temp }}/image\n", step)
                build = body.split("- name: Build every platform\n", 1)[1].split("\n      - ", 1)[0]
                self.assertIn("run: bash .common/release/platforms.sh build", build)
                self.assertIn("CONTEXT: target/${{ inputs.context }}\n", build)
                self.assertIn("BUILD_ARGS: ${{ inputs.build-args }}\n", build)
                qemu = order.index("QEMU, to build every platform")
                self.assertLess(order.index("Source of this workflow, inputs"), qemu)
                self.assertLess(qemu, order.index("docker/setup-buildx-action"))
                self.assertLess(order.index("docker/setup-buildx-action"), order.index("Build every platform"))
                self.assertEqual(order.index(trivy), order.index("Build every platform") + 1)
                self.assertNotRegex(body, r"login|github\.token|secrets|GITHUB_TOKEN|\n +(?:if|continue-on-error):",
                                    "no credential in reach of the build, no step that can be skipped or ignored")
                self.assertNotIn("push", body.replace("github.event_name", "").replace("persist-credentials", "")
                                 .replace("$EVENT == push", "").replace("publishing runs on a push", ""))

    def test_only_a_private_repository_builds_elsewhere(self):
        """GH-108: the caller's runner builds and publishes in a private repository only, by an expression GitHub reads
        before any machine takes the job; the job that signs stays on GitHub's runner."""
        want = "    runs-on: ${{ github.event.repository.private && fromJSON(inputs.runner) || 'ubuntu-26.04' }}\n"
        for name in ("image-build.yml", "image.yml"):
            text = read(name)
            with self.subTest(workflow=name):
                taken = [j for j, body in jobs(text).items() if want in body]
                self.assertEqual(taken, ["build", "publish"] if name == "image.yml" else ["build"])
                self.assertRegex(text, r"\n      runner:\n        description: .*\n        type: string\n"
                                       r"        default: '\"ubuntu-26.04\"'\n")
                self.assertEqual(text.count("inputs.runner"), len(taken), "read nowhere else")
        self.assertIn("\n    runs-on: ubuntu-26.04\n", jobs(read("image.yml"))["attest"])

    def test_the_job_with_the_rights_only_publishes(self):
        """image.yml: the job that holds the rights checks out nothing of the caller, builds nothing and pushes what
        the job without rights built and scanned; it takes from that job its digest alone."""
        text = read("image.yml")
        build, publish = (jobs(text)[j] for j in ("build", "publish"))
        self.assertIn("\n    needs: build\n", "\n" + publish)
        self.assertEqual(publish.count("actions/checkout@"), 1)     # this repository's scripts
        for word in ("path: target", "inputs.context", "inputs.file", "inputs.build-args", "inputs.trivy-ignore",
                     "build-push-action", "buildx build", "platforms.sh", "setup-qemu"):
            self.assertNotIn(word, publish)
        self.assertEqual(re.findall(r"needs\.[\w.-]+", publish), ["needs.build.outputs.digest"])
        out = re.search(r"(?m)^    outputs:\n((?:      .*\n)+)", build).group(1)
        self.assertEqual(out, "      digest: ${{ steps.build.outputs.digest }}\n")
        artifact = "name: image-${{ inputs.image }}\n"
        self.assertIn(artifact, build.split("actions/upload-artifact@", 1)[1])
        self.assertIn(artifact, publish.split("actions/download-artifact@", 1)[1])
        self.assertIn("path: ${{ runner.temp }}/image/\n", build.split("actions/upload-artifact@", 1)[1])
        self.assertIn("overwrite: true", build.split("actions/upload-artifact@", 1)[1])
        self.assertIn("path: ${{ runner.temp }}/image\n", publish.split("actions/download-artifact@", 1)[1])
        self.assertIn("group: image-publish-${{ github.repository }}-${{ inputs.image }}\n", publish)
        self.assertNotRegex(publish, r"(?m)^    if:", "publish runs only when build, its scan included, succeeded")
        steps = re.split(r"(?m)^      - ", publish.split("    steps:\n", 1)[1])[1:]
        names = [re.match(r"(?:name: |uses: )([^@\n]+)", s).group(1) for s in steps]
        self.assertEqual(names, ["Source of this workflow, inputs", "Image name", "Scripts at the commit of this workflow",
                                 "actions/download-artifact", "docker/login-action",
                                 "Publish the scanned image, digest unchanged",
                                 "Moving tags on the published digest",
                                 "Empty the artifact, which counts in the storage of a private repository"])
        self.assertEqual(step_run(publish, names[5]), 'bash .common/release/push-layout.sh "$RUNNER_TEMP/image"\n'
                         'echo "digest=$DIGEST" >> "$GITHUB_OUTPUT"')
        self.assertEqual([n for n, s in zip(names, steps) if "continue-on-error:" in s], names[-2:])
        self.assertIn("path: ${{ runner.temp }}/image/oci-layout ", steps[-1])
        self.assertIn("overwrite: true", steps[-1])

    def test_qemu_pinned(self):
        """setup-qemu-action pinned by full commit with its version in a comment; its binfmt image by version and
        digest, the same in both image workflows, never cached (the cache would outlive the job's checks)."""
        pins = set()
        for name in ("image-build.yml", "image.yml"):
            text = read(name)
            with self.subTest(workflow=name):
                uses = re.findall(r"(?m)^ +uses: docker/setup-qemu-action@(\S+)(.*)$", text)
                self.assertEqual(len(uses), 1)
                self.assertRegex(uses[0][0], r"^[0-9a-f]{40}$")
                self.assertRegex(uses[0][1], r"^ # v\d+\.\d+\.\d+$")
                step = text.split("uses: docker/setup-qemu-action@", 1)[1].split("\n      - ", 1)[0]
                self.assertIn("image: ${{ env.BINFMT_IMAGE }}\n", step + "\n")
                self.assertIn("cache-image: false", step)
                binfmt = r"\n  BINFMT_IMAGE: (docker\.io/tonistiigi/binfmt:qemu-v[\d.]+@sha256:[0-9a-f]{64})\n"
                pins |= set(re.findall(binfmt, text))
                pins.add(uses[0])
        self.assertEqual(len(pins), 2, pins)

    def test_release_of_this_repository(self):
        text = read("release.yml")
        self.assertIn("uses: $/.github/workflows/version.yml\n    permissions:\n", text)
        self.assertEqual(permissions(jobs(text)["version"]), {"contents": "write"})
        check = read("check.yml")
        self.assertIn("uses: $/.github/workflows/version-check.yml\n    permissions:\n", check)
        self.assertRegex(check, r"\n  check:\n    needs: \[common, version, tests, before-after, guide-site, renovate\]\n    if: \$\{\{ always\(\) \}\}\n")


class RunnerChoice(unittest.TestCase):
    """runner-choice.yml: the self-hosted runner when one that holds every label asked for is online, read again before
    falling back to GitHub's; GitHub's at once when the list is unreadable, the token absent or the switch set (ORG-7.8)."""

    NUC, GH = '["self-hosted","docker"]', '"ubuntu-26.04"'
    TOKEN = "never-printed"

    def run_step(self, reads, token=TOKEN, switch="", runner='["self-hosted", "docker"]', fallback='"ubuntu-26.04"',
                 deadline="150", private="true"):
        """`reads`: one item per call of curl: a runners list (status, labels), None for a refused call, or a string
        written as the body of a call that succeeds."""
        script = step_run(jobs(read("runner-choice.yml"))["choose"], "Runner chosen")
        with tempfile.TemporaryDirectory() as d:
            for i, item in enumerate(reads):
                if item is None:
                    continue
                body = item if isinstance(item, str) else json.dumps({"runners": [
                    {"status": st, "labels": [{"name": n} for n in names]} for st, names in item]})
                with open(os.path.join(d, "read%d" % (i + 1)), "w") as f:
                    f.write(body)
            with open(os.path.join(d, "curl"), "w") as f:
                f.write('#!/bin/bash\nn=$(( $(cat "$D/count" 2>/dev/null || echo 0) + 1 )); echo $n > "$D/count"\n'
                        'for a in "$@"; do case $a in @*) cat "${a#@}" >> "$D/headers";; esac; done\n'
                        'echo "$@" >> "$D/log"\n[ -e "$D/read$n" ] || exit 22\ncat "$D/read$n"\n')
            with open(os.path.join(d, "sleep"), "w") as f:
                f.write('#!/bin/bash\necho "sleep $1" >> "$D/log"\n')
            for x in ("curl", "sleep"):
                os.chmod(os.path.join(d, x), 0o755)
            out = os.path.join(d, "out")
            env = {**os.environ, "PATH": d + os.pathsep + os.environ["PATH"], "D": d, "GITHUB_OUTPUT": out,
                   "TOKEN": token, "ORG": "bowler-hats", "SWITCH": switch, "RUNNER": runner, "FALLBACK": fallback,
                   "API": "https://api.github.com", "READS": "4", "PAUSE": "15", "DEADLINE": deadline,
                   "PRIVATE": private}
            r = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", script], env=env,
                               capture_output=True, text=True)
            files = {}
            for name in ("out", "log", "headers"):
                path = os.path.join(d, name)
                files[name] = ""
                if os.path.exists(path):
                    with open(path, encoding="utf-8") as f:
                        files[name] = f.read()
        return r, files["out"], files["log"], files["headers"]

    def test_online_at_first_read(self):
        r, got, log, headers = self.run_step([[("online", ["self-hosted", "docker"])]])
        self.assertEqual((r.returncode, got), (0, "runner=%s\n" % self.NUC), r.stderr)
        self.assertEqual(log.count("orgs/bowler-hats/actions/runners"), 1)
        self.assertNotIn("sleep", log)
        self.assertEqual(headers, "Authorization: Bearer %s\n" % self.TOKEN)
        self.assertNotIn(self.TOKEN, log + r.stdout + r.stderr, "the token is never in curl's arguments or the log")

    def test_only_a_private_repository(self):
        """Anything but a private repository gets GitHub's runner, a matching runner online and the token given; the list
        is not read (GH-118)."""
        self.assertIn("\n          PRIVATE: ${{ github.event.repository.private }}\n",
                      jobs(read("runner-choice.yml"))["choose"])
        for private in ("false", "", "null", "True"):
            with self.subTest(private=private):
                r, got, log, headers = self.run_step([[("online", ["self-hosted", "docker"])]], private=private)
                self.assertEqual((r.returncode, got), (0, "runner=%s\n" % self.GH), r.stderr)
                self.assertEqual((log, headers), ("", ""), "no read, the token unused")
                self.assertIn("not known as private", r.stdout)

    def test_read_again_while_the_runners_register(self):
        """The false fallbacks of December: none online a few seconds after a cancelled run, back on a later read."""
        empty, busy_other = [("offline", ["self-hosted", "docker"])], [("online", ["self-hosted", "other"])]
        r, got, log, _ = self.run_step([empty, busy_other, [("online", ["self-hosted", "docker"])]])
        self.assertEqual((r.returncode, got), (0, "runner=%s\n" % self.NUC), r.stderr)
        self.assertEqual(log.count("sleep 15"), 2)

    def test_every_label_asked_for(self):
        """A runner counts when it holds every label of `runner`, as GitHub matches them (GH-108): the ordinary runners
        online say nothing of the machine that has Docker, nor the other way round."""
        ordinary, vm = ["self-hosted", "Linux", "X64", "docker"], ["docker-vm", "other-label"]
        docker_runner, machine, three = '["self-hosted","docker"]', '"docker-vm"', '["self-hosted","linux","x64"]'
        for runner, runners, found in (
                (docker_runner, [("online", ordinary)], True), (docker_runner, [("online", vm)], False),
                (machine, [("online", vm)], True), (machine, [("online", ordinary)], False),
                (machine, [("offline", vm), ("online", ordinary)], False),
                (machine, [("online", ["docker-vm-old"])], False), (machine, [("online", ["Docker-VM"])], True),
                (three, [("online", ordinary)], True), ('["docker-vm"]', [("online", vm)], True),
                ('"Docker-VM"', [("online", vm)], True),
                (docker_runner, [("online", ["self-hosted"]), ("online", ["docker"])], False),
                (docker_runner, [("online", [])], False)):
            with self.subTest(runner=runner, runners=runners):
                r, got, _, _ = self.run_step([runners] * 4, runner=runner)
                self.assertEqual((r.returncode, got), (0, "runner=%s\n" % (runner if found else self.GH)), r.stderr)

    def test_fallback_after_four_empty_reads(self):
        r, got, log, _ = self.run_step([[]] * 4)
        self.assertEqual((r.returncode, got), (0, "runner=%s\n" % self.GH), r.stderr)
        self.assertEqual(log.count("sleep 15"), 3)
        self.assertIn("after 4 reads", r.stdout)

    def test_no_pause_past_the_deadline(self):
        r, got, log, _ = self.run_step([[]] * 4, deadline="30")
        self.assertEqual((r.returncode, got), (0, "runner=%s\n" % self.GH), r.stderr)
        self.assertNotIn("sleep", log)
        self.assertIn("no time left", r.stdout)

    def test_time_budget_inside_the_timeout(self):
        """Worst case: every read takes its whole bound (two tries, 20 s), the last pause starts just before the
        deadline: the job still ends before its timeout."""
        body = jobs(read("runner-choice.yml"))["choose"]
        timeout = int(re.search(r"timeout-minutes: (\d+)", body).group(1)) * 60
        deadline = int(re.search(r"DEADLINE: (\d+)", body).group(1))
        pause = int(re.search(r"PAUSE: (\d+)", body).group(1))
        bound = int(re.search(r"--retry-max-time (\d+)", body).group(1))
        self.assertIn("--retry 1 ", body)
        self.assertIn("(( SECONDS + PAUSE + 25 < DEADLINE ))", body)
        # The last pause starts before DEADLINE - PAUSE - 25 and its read ends before DEADLINE - 25 + bound; twenty
        # seconds more for the job's start and the reads before.
        self.assertLessEqual(bound, 25)
        self.assertLess(deadline - 25 + bound + 20, timeout)
        self.assertGreater(pause, 0)

    def test_fallback_at_once(self):
        empty_ok, two = "", '{"runners": []} {"runners": []}'
        for kw, why in (({"reads": [None]}, "unreadable"), ({"reads": [empty_ok]}, "unreadable"),
                        ({"reads": [two]}, "unreadable"), ({"reads": ["not json"]}, "unreadable"),
                        ({"reads": [[], None]}, "unreadable"), ({"reads": [], "token": ""}, "absent"),
                        ({"reads": [[("online", ["docker"])]], "switch": "No"}, "RUNNER_DOCKER=no")):
            with self.subTest(why=why, reads=kw["reads"]):
                r, got, log, _ = self.run_step(**kw)
                self.assertEqual((r.returncode, got), (0, "runner=%s\n" % self.GH), r.stdout + r.stderr)
                self.assertIn(why, r.stdout)
                self.assertLessEqual(log.count("sleep"), 1 if kw["reads"] == [[], None] else 0)

    def test_inputs_cannot_add_an_output(self):
        for runner, ok in (('["self-hosted", "linux", "x64"]', True), ('"ubuntu-latest"', True),
                           ('["self-hosted"]\nrunner="ubuntu-latest"', False), ("[]", False), ("{}", False),
                           ("[1]", False), ("self-hosted", False), ('[""]', False), ('""', False),
                           ('["self-hosted","docker"] "runner=x"', False), ("", False)):
            with self.subTest(runner=runner):
                r, got, _, _ = self.run_step([[("online", ["self-hosted", "Linux", "X64", "ubuntu-latest"])]],
                                             runner=runner)
                self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
                if not ok:
                    self.assertEqual(got, "")
                    self.assertNotIn("::", r.stdout.replace("::error::", ""), "the input is never echoed")
                else:
                    self.assertEqual(got.count("\n"), 1)


if __name__ == "__main__":
    unittest.main()
