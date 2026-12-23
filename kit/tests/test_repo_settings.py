"""Tests of kit/repo-settings.sh with a stand-in for gh (no network). Run: python3 -m unittest discover -s kit/tests"""

import json
import os
import stat
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCRIPT = os.path.join(ROOT, "kit", "repo-settings.sh")

# A fake gh: logs its arguments, keeps one JSON state per repository, answers GET, PATCH and POST.
FAKE = r'''#!/usr/bin/env python3
import json, os, re, sys
args = sys.argv[1:]
open(os.environ["FAKE_LOG"], "a").write(json.dumps(args) + "\n")
state = json.load(open(os.environ["FAKE_STATE"]))
method = args[args.index("-X") + 1] if "-X" in args else "GET"
path = args[1] if args[1] != "-X" else args[3]
fields = {}
for i, a in enumerate(args):
    if a in ("-f", "-F"):
        k, v = args[i + 1].split("=", 1)
        fields[k] = {"true": True, "false": False}.get(v, v) if a == "-F" else v
if method == "POST":
    if os.environ.get("FAKE_POST_FAILS") == "1":
        sys.exit(1)
    state[fields["name"]] = {"delete_branch_on_merge": False, "allow_squash_merge": True, "allow_merge_commit": True,
                             "allow_rebase_merge": True, "squash_merge_commit_title": "COMMIT_OR_PR_TITLE",
                             "squash_merge_commit_message": "COMMIT_MESSAGES"}
    state[fields["name"]].update({k: v for k, v in fields.items() if k not in ("name", "visibility")})
    json.dump(state, open(os.environ["FAKE_STATE"], "w")); print("1"); sys.exit(0)
repo = path.split("/")[2]
if os.environ.get("FAKE_GET_FAILS") == "1" and method == "GET":
    sys.stderr.write("HTTP 502\n"); sys.exit(1)
if repo not in state:
    sys.stderr.write("gh: Not Found (HTTP 404)\n"); sys.exit(1)
if method == "PATCH":
    if os.environ.get("FAKE_IGNORE_PATCH") != "1":
        state[repo].update(fields)
    json.dump(state, open(os.environ["FAKE_STATE"], "w")); print("1"); sys.exit(0)
r = state[repo]
if "--jq" in args and args[args.index("--jq") + 1] == ".id":
    print("1"); sys.exit(0)
# the read-back expression: every field it names, in its order, as jq would print them
expr = args[args.index("--jq") + 1]
names = re.findall(r"\\\(\.(\w+)\)", expr)
print(" ".join(str(r[n]).lower() if isinstance(r[n], bool) else r[n] for n in names))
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
        self.write({"old": {"delete_branch_on_merge": False, "allow_squash_merge": True, "allow_merge_commit": True,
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
        self.assertIn("old: true true false false PR_TITLE PR_BODY", p.stdout)
        patch = [c for c in self.calls() if "PATCH" in c][0]
        self.assertIn("delete_branch_on_merge=true", patch)
        self.assertEqual(patch[patch.index("delete_branch_on_merge=true") - 1], "-F")  # a JSON boolean, not a string

    def test_create_then_set(self):
        p = self.run_script("--create", "private", "fresh")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(any("POST" in c and "visibility=private" in c and "auto_init=true" in c for c in self.calls()))
        self.assertIn("fresh: true true false false PR_TITLE PR_BODY", p.stdout)

    def test_create_skips_an_existing_repository(self):
        p = self.run_script("--create", "public", "old")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(any("POST" in c for c in self.calls()))

    def test_setting_not_kept_fails(self):
        p = self.run_script("old", FAKE_IGNORE_PATCH="1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("expected", p.stderr)

    def test_missing_repository_fails_but_others_go_on(self):
        p = self.run_script("missing", "old")
        self.assertEqual(p.returncode, 1)
        self.assertIn("missing: settings not applied", p.stderr)
        self.assertIn("old: true true false false PR_TITLE PR_BODY", p.stdout)

    def test_usage(self):
        self.assertEqual(self.run_script().returncode, 2)
        self.assertEqual(self.run_script("--create", "internal", "x").returncode, 2)
        for bad in ("org/x", "x?y", "-x", "..", ""):
            self.assertEqual(self.run_script(bad).returncode, 2, bad)
        self.assertEqual(self.run_script("old", "--create", "public").returncode, 2)

    def test_creation_carries_the_settings(self):
        self.run_script("--create", "public", "fresh")
        post = [c for c in self.calls() if "POST" in c][0]
        self.assertIn("delete_branch_on_merge=true", post)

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
