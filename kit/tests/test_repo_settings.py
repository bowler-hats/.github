"""Tests of kit/repo-settings.sh with a stand-in for gh (no network). Run: python3 -m unittest discover -s kit/tests"""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCRIPT = os.path.join(ROOT, "kit", "repo-settings.sh")
SETTINGS = os.path.join(ROOT, "kit", "repo-settings.json")

# A fake gh: logs its arguments, keeps one JSON state per repository, answers GET, PATCH and POST.
FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
args = sys.argv[1:]
open(os.environ["FAKE_LOG"], "a").write(json.dumps(args) + "\n")
state = json.load(open(os.environ["FAKE_STATE"]))
method = args[args.index("-X") + 1] if "-X" in args else "GET"
path = args[1] if args[1] != "-X" else args[3]
given = args[args.index("--input") + 1] if "--input" in args else None
fields = json.load(sys.stdin if given == "-" else open(given)) if given else {}
if fields and method == "POST":
    open(os.environ["FAKE_LOG"], "a").write(json.dumps({"POST": fields}) + "\n")
for i, a in enumerate(args):
    if a in ("-f", "-F"):
        k, v = args[i + 1].split("=", 1)
        fields[k] = {"true": True, "false": False}.get(v, v) if a == "-F" else v
if method == "POST":
    if os.environ.get("FAKE_POST_FAILS") == "1":
        sys.exit(1)
    state[fields["name"]] = {"delete_branch_on_merge": False, "allow_squash_merge": True, "allow_merge_commit": True, "allow_auto_merge": False,
                             "allow_rebase_merge": True, "squash_merge_commit_title": "COMMIT_OR_PR_TITLE",
                             "squash_merge_commit_message": "COMMIT_MESSAGES"}
    if os.environ.get("FAKE_BARE_POST") != "1":
        state[fields["name"]].update({k: v for k, v in fields.items() if k not in ("name", "private")})
    state[fields["name"]]["visibility"] = "private" if fields.get("private") else fields["visibility"]
    json.dump(state, open(os.environ["FAKE_STATE"], "w")); print("1"); sys.exit(0)
repo = path.split("/")[2]
if repo not in state:  # GitHub ignores the case of a name, and follows an old name to the repository that left it
    repo = next((r for r in state if r.lower() == repo.lower()), json.loads(os.environ.get("FAKE_RENAMED", "{}")).get(repo, repo))
if os.environ.get("FAKE_GET_FAILS") == "1" and method == "GET":
    sys.stderr.write("HTTP 502\n"); sys.exit(1)
if repo not in state:
    sys.stderr.write("gh: Not Found (HTTP 404)\n"); sys.exit(1)
if method == "PATCH":
    if os.environ.get("FAKE_PATCH_REFUSED") == "1":
        sys.stderr.write("HTTP 403\n"); sys.exit(1)
    if os.environ.get("FAKE_IGNORE_PATCH") != "1":
        state[repo].update(fields)
    json.dump(state, open(os.environ["FAKE_STATE"], "w")); print("1"); sys.exit(0)
# gh evaluates --jq itself; jq reads the same expressions
p = subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(dict({"visibility": "public"}, **state[repo], id=1, full_name="org/" + repo)), text=True)
sys.exit(p.returncode)
'''


class RepoSettings(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.gh = os.path.join(self.dir, "gh")
        with open(self.gh, "w") as f:
            f.write(FAKE)
        os.chmod(self.gh, os.stat(self.gh).st_mode | stat.S_IEXEC)
        self.state = os.path.join(self.dir, "state.json")
        self.log = os.path.join(self.dir, "log")
        self.write({"old": {"delete_branch_on_merge": False, "allow_squash_merge": True, "allow_merge_commit": True, "allow_auto_merge": False,
                            "allow_rebase_merge": True, "squash_merge_commit_title": "COMMIT_OR_PR_TITLE",
                            "squash_merge_commit_message": "COMMIT_MESSAGES"}})

    def write(self, state):
        with open(self.state, "w") as f:
            json.dump(state, f)

    def run_script(self, *args, **env):
        e = dict(os.environ, GH=self.gh, FAKE_STATE=self.state, FAKE_LOG=self.log, ORG="org", **env)
        return subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, env=e)

    def calls(self):
        with open(self.log) as f:
            return [json.loads(line) for line in f]

    def test_existing_repository_is_set_and_read_back(self):
        p = self.run_script("old")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("old: settings applied and read back", p.stdout)
        with open(self.state) as f, open(SETTINGS) as g:
            state, wanted = json.load(f)["old"], json.load(g)
        self.assertEqual({k: state[k] for k in wanted}, wanted)

    def test_the_list(self):
        # A change here changes every repository of the organization, and what its control calls right.
        with open(SETTINGS) as f:
            self.assertEqual(json.load(f), {
                "allow_auto_merge": False, "allow_merge_commit": False, "allow_rebase_merge": False,
                "allow_squash_merge": True, "delete_branch_on_merge": True,
                "squash_merge_commit_message": "PR_BODY", "squash_merge_commit_title": "PR_TITLE"})

    def test_each_setting_not_kept_is_named(self):
        with open(SETTINGS) as f:
            wanted = json.load(f)
        for key, value in wanted.items():
            wrong = (not value) if isinstance(value, bool) else "OTHER"
            for got in (dict(wanted, **{key: wrong}), {k: v for k, v in wanted.items() if k != key}):
                self.write({"old": got})
                p = self.run_script("old", FAKE_IGNORE_PATCH="1")
                self.assertEqual(p.returncode, 1, key)
                self.assertRegex(p.stderr, rf": {key}=(true|false|OTHER|null)\n$")

    def test_the_list_missing_empty_or_broken(self):
        for content, code in ((None, 2), ("", 2), ("{}", 1), ("{", 1)):
            with tempfile.TemporaryDirectory() as d:
                script = shutil.copy(SCRIPT, d)
                if content is not None:
                    with open(os.path.join(d, "repo-settings.json"), "w") as f:
                        f.write(content)
                e = dict(os.environ, GH=self.gh, FAKE_STATE=self.state, FAKE_LOG=self.log, ORG="org")
                p = subprocess.run(["bash", script, "old"], capture_output=True, text=True, env=e)
                self.assertEqual(p.returncode, code, (content, p.stderr))
                self.assertNotIn("applied", p.stdout)

    def posted(self):
        return [c["POST"] for c in self.calls() if isinstance(c, dict)]

    def test_create_with_its_settings(self):
        with open(SETTINGS) as f:
            wanted = json.load(f)
        for visibility, asked in (("private", {"private": True}), ("public", {"visibility": "public"})):
            # refused, the change of a setting does not matter: the creation carried them all (a cloud session)
            p = self.run_script("--create", visibility, "fresh-" + visibility, FAKE_PATCH_REFUSED="1")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("settings applied and read back", p.stdout)
            self.assertEqual(self.posted()[-1], dict(wanted, name="fresh-" + visibility, auto_init=True, **asked))

    def test_create_with_a_description(self):
        text = 'Un outil "simple", l\'essai \\ é.'
        p = self.run_script("--create", "private", "--description", text, "fresh")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.posted()[-1]["description"], text)
        for bad in (("--description", text, "old"), ("--create", "private", "--description", text, "a", "b"),
                    ("--create", "private", "--description", "", "a"), ("--create", "private", "--description", "a\nb", "a")):
            self.assertEqual(self.run_script(*bad).returncode, 2, bad)

    def test_a_creation_that_drops_the_settings(self):
        p = self.run_script("--create", "private", "fresh", FAKE_BARE_POST="1")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(any("PATCH" in c for c in self.calls()))
        p = self.run_script("--create", "private", "other", FAKE_BARE_POST="1", FAKE_PATCH_REFUSED="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("other: settings not applied", p.stderr)

    def test_create_skips_an_existing_repository(self):
        p = self.run_script("--create", "public", "old")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(any("POST" in c for c in self.calls()))

    def test_create_refuses_the_other_visibility(self):
        p = self.run_script("--create", "private", "old")
        self.assertEqual(p.returncode, 1)
        self.assertIn("old: already exists as public, not private", p.stderr)
        self.assertFalse(any("POST" in c or "PATCH" in c for c in self.calls()))

    def test_create_under_the_old_name_of_a_renamed_repository(self):
        # GitHub answers for "was" with "old": the name is free, and only a creation ends the redirect.
        p = self.run_script("--create", "public", "was", FAKE_RENAMED='{"was": "old"}')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(any(f["name"] == "was" for f in self.posted()))
        self.assertIn("was: settings applied and read back", p.stdout)
        with open(self.state) as f:
            state = json.load(f)
        self.assertIn("was", state)
        self.assertTrue(state["old"]["allow_merge_commit"], "the renamed repository is left alone")

    def test_an_old_name_without_create_changes_nothing(self):
        p = self.run_script("was", FAKE_RENAMED='{"was": "old"}')
        self.assertEqual(p.returncode, 1)
        self.assertIn("was: old name of org/old, nothing changed", p.stderr)
        self.assertFalse(any("PATCH" in c for c in self.calls()))

    def test_the_case_of_a_name_does_not_matter(self):
        for args in (("OLD",), ("--create", "public", "Old")):
            p = self.run_script(*args)
            self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(any("POST" in c for c in self.calls()))

    def test_setting_not_kept_fails(self):
        p = self.run_script("old", FAKE_IGNORE_PATCH="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("read back with another value", p.stderr)

    def test_missing_repository_fails_but_others_go_on(self):
        p = self.run_script("missing", "old")
        self.assertEqual(p.returncode, 1)
        self.assertIn("missing: settings not applied", p.stderr)
        self.assertIn("old: settings applied and read back", p.stdout)

    def test_usage(self):
        self.assertEqual(self.run_script().returncode, 2)
        self.assertEqual(self.run_script("--create", "internal", "x").returncode, 2)
        for bad in ("org/x", "x?y", "-x", "..", ""):
            self.assertEqual(self.run_script(bad).returncode, 2, bad)
        self.assertEqual(self.run_script("old", "--create", "public").returncode, 2)

    def test_creation_failure(self):
        p = self.run_script("--create", "private", "fresh", FAKE_POST_FAILS="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("fresh: creation failed", p.stderr)

    def test_unknown_existence_creates_nothing(self):
        p = self.run_script("--create", "private", "fresh", FAKE_GET_FAILS="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("cannot tell whether it exists", p.stderr)
        self.assertFalse(any("POST" in c for c in self.calls()))


if __name__ == "__main__":
    unittest.main()
