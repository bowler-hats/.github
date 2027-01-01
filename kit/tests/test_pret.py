"""Tests of kit/template/tools/pret.sh against a fake gh and a fake changie, with a real git repository and a bare
origin in a temporary directory. Run: python3 -m unittest discover -s kit/tests"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PRET = os.path.join(HERE, "..", "template", "tools", "pret.sh")
OLD = "2000-01-01T00:00:00Z"


def read(path):
    with open(path) as f:
        return f.read()


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Pret(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.origin = os.path.join(self.tmp, "origin.git")
        self.work = os.path.join(self.tmp, "work")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", self.work], check=True)
        for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.work, "config", k, v)
        self.write("README.md", "readme\n")
        self.write("src/app.txt", "one\n")
        self.write(".changes/unreleased/.gitkeep", "")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "start")
        git(self.work, "remote", "add", "origin", self.origin)
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "checkout", "-qb", "feature")
        with open(os.path.join(self.bin, "gh"), "w") as f:
            f.write('#!/bin/sh\nexec python3 "%s" "$@"\n' % os.path.join(HERE, "fake_gh.py"))
        os.chmod(os.path.join(self.bin, "gh"), 0o755)
        os.symlink(os.path.join(HERE, "fake_changie.sh"), os.path.join(self.bin, "changie"))
        self.state = {
            "pulls": {"7": {"branch": "feature", "draft": True, "live": True, "author": "someone",
                            "body": "Relecture: cibl\u00e9e Opus\nRegistre:\n- GH-1 : closed\n"}},
            "files": {},
            "check_runs": [{"id": 101, "name": "check", "status": "completed", "conclusion": "success",
                            "started_at": OLD, "completed_at": OLD}],
        }
        self.log = os.path.join(self.tmp, "gh.log")
        self.changie_log = os.path.join(self.tmp, "changie.log")
        open(self.log, "w").close()
        open(self.changie_log, "w").close()

    def write(self, path, text):
        full = os.path.join(self.work, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    def commit(self, path, text, message="change"):
        self.write(path, text)
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", message)

    def run_pret(self, *args, **env_extra):
        path = os.path.join(self.tmp, "state.json")
        with open(path, "w") as f:
            json.dump(self.state, f)
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"], FAKE_STATE=path,
                   FAKE_ORIGIN=self.origin, FAKE_LOG=self.log, FAKE_CHANGIE_LOG=self.changie_log,
                   PRET_REPO="org/repo", PRET_WAIT="0", PRET_TIMEOUT="1", PRET_SETTLE="0", PRET_REQUIRED="check",
                   CHANGIE="changie")
        env.update(env_extra)
        r = subprocess.run(["bash", PRET, *args], cwd=self.work, env=env, capture_output=True, text=True,
                           timeout=60)
        self.after = json.loads(read(path))
        return r

    def calls(self):
        return [json.loads(line) for line in read(self.log).splitlines()]

    # Private names (public repositories): the list is PRET_NAMES here, or a sibling clone of the owner.
    NAMES = "# test list\nZorblax\n=QUUX\nacme-secret-repo\nbowler-hats/common\n"

    FORM = ("What: x\nWhy: y\nUnchanged: permissions, secrets, triggers and workflows\nRisk: low\n\n"
            "## D\u00e9tail (fran\u00e7ais)\n\n")

    def names_file(self):
        path = os.path.join(self.tmp, "names.txt")
        with open(path, "w") as f:
            f.write(self.NAMES)
        return path

    def test_the_before_and_after_of_the_merged_head_is_printed(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["artifacts"] = [
            {"id": 5, "name": "before-after-to-check.html", "expired": False, "workflow_run": {"id": 50, "head_sha": "HEAD"}},
            {"id": 6, "name": "before-after.html", "expired": False, "workflow_run": {"id": 60, "head_sha": "HEAD"}},
            {"id": 7, "name": "before-after.html", "expired": True, "workflow_run": {"id": 70, "head_sha": "HEAD"}},
            {"id": 8, "name": "before-after.html", "expired": False, "workflow_run": {"id": 80, "head_sha": "0" * 40}}]
        r = self.run_pret(PRET_TEST="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("https://github.com/org/repo/actions/runs/60/artifacts/6\n", r.stderr)
        self.assertEqual(r.stderr.count("/artifacts/"), 1)

    def test_a_before_and_after_to_look_at_is_said(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["artifacts"] = [
            {"id": 9, "name": "before-after-to-check.html", "expired": False, "workflow_run": {"id": 90, "head_sha": "HEAD"}}]
        r = self.run_pret(PRET_TEST="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/runs/90/artifacts/9 (not everything could be compared: look at its top)", r.stderr)

    def test_an_unreadable_before_and_after_does_not_hold_the_merge(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["artifacts"] = "down"
        r = self.run_pret(PRET_TEST="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("/artifacts/", r.stderr)

    def test_no_before_and_after_says_nothing(self):
        self.commit("dev/notes.md", "notes\n")
        r = self.run_pret(PRET_TEST="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("before and after", r.stderr)

    def test_private_repository_skips_the_names_check(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Requested by Zorblax"
        r = self.run_pret(PRET_NAMES=os.path.join(self.tmp, "absent"), PRET_TEST="1")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_public_repository_with_a_clean_text_merges(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = self.FORM + "Les Zorblaxes et les quux, dans le cas common"
        r = self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)

    def test_public_repository_stops_on_a_name_in_the_body_without_naming_it(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = self.FORM + "Voir https://github.com/bowler-hats/common/pull/1 et QUUX."
        r = self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("body of pull request #7 holds private-names entry 2 4", r.stderr)
        self.assertNotIn("QUUX", r.stderr)
        self.assertNotIn("merged", self.after)
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_public_repository_stops_on_a_name_in_the_title(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["title"] = "Fix for ZORBLAX"
        self.state["pulls"]["7"]["body"] = self.FORM
        r = self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("title of pull request #7 holds private-names entry 1", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_public_repository_without_a_list_does_not_merge(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = self.FORM
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no private-names list found", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_unreadable_visibility_does_not_merge(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility_fails"] = True
        self.state["pulls"]["7"]["body"] = self.FORM
        r = self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("cannot read the visibility", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_unknown_visibility_is_checked_as_public(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "internal"
        self.state["pulls"]["7"]["body"] = self.FORM + "hello acme-secret-repo"
        r = self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("holds private-names entry 3", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_reads_the_list_from_the_default_branch_of_a_sibling_clone(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = self.FORM + "hello acme-secret-repo"
        # a sibling clone of the owner (org/…), list committed on its origin; its working tree says otherwise
        lists = os.path.join(self.tmp, "lists.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", lists], check=True)
        seed = os.path.join(self.tmp, "seed")
        subprocess.run(["git", "clone", "-q", lists, seed], check=True, capture_output=True)
        for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(seed, "config", k, v)
        with open(os.path.join(seed, "private-names.txt"), "w") as f:
            f.write(self.NAMES)
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "list")
        git(seed, "push", "-q", "origin", "main")
        sib = os.path.join(self.tmp, "sibling")
        subprocess.run(["git", "clone", "-q", lists, sib], check=True, capture_output=True)
        git(sib, "remote", "set-url", "origin", "https://github.com/org/lists.git")
        git(sib, "config", "url.%s.insteadOf" % lists, "https://github.com/org/lists.git")
        with open(os.path.join(sib, "private-names.txt"), "w") as f:
            f.write("nothing\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("body of pull request #7 holds private-names entry 3", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_names_file_ignored_outside_the_tests(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = self.FORM
        r = self.run_pret(PRET_NAMES=self.names_file())                  # no PRET_TEST: the lookup runs
        self.assertEqual(r.returncode, 1)
        self.assertIn("no private-names list found", r.stderr)
        self.assertNotIn("merged", self.after)

    # The vectors shared with the garde plugin's hook (garde/tests/test_private_names.py): same verdicts.
    VECTORS = (("hello Zorblax", "1"), ("ZORBLAX!", "1"), ("Zorblaxes", ""), ("my_Zorblax", ""), ("quux", ""),
               ("QUUX.", "2"), ("see acme-secret-repo/x", "3"), ("acme-secret-repo2", ""), ("the common case", ""),
               ("https://github.com/bowler-hats/common/pull/1", "4"), ("zorblax.", "1"), ("\u00e9Zorblax", ""),
               ("Spaced", "5"), ("spaced", ""), ("STRASSE", "6"), ("strasse", "6"), ("Stra\u00dfen", ""))
    VECTOR_LIST = "# test list\nZorblax\n\n  =QUUX  \nacme-secret-repo\nbowler-hats/common\n= Spaced\nStra\u00dfe\n=\n"

    def test_shared_vectors(self):
        func = subprocess.run(["sed", "-n", "/^names_found() {/,/^}/p", PRET], capture_output=True, text=True,
                              check=True).stdout
        for text, entry in self.VECTORS:
            with self.subTest(text=text):
                r = subprocess.run(["bash", "-c", func + '\nprintf %s "$1" | names_found "$2"', "-", text,
                                    self.VECTOR_LIST], capture_output=True, text=True, check=True)
                self.assertEqual(r.stdout.strip(), entry)

    def test_fetches_the_owner_clones_when_none_has_the_list_yet(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = self.FORM + "hello acme-secret-repo"
        lists = os.path.join(self.tmp, "lists.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", lists], check=True)
        sib = os.path.join(self.tmp, "sibling")                       # cloned before the list existed
        subprocess.run(["git", "clone", "-q", lists, sib], check=True, capture_output=True)
        git(sib, "remote", "set-url", "origin", "https://github.com/org/lists.git")
        git(sib, "config", "url.%s.insteadOf" % lists, "https://github.com/org/lists.git")
        seed = os.path.join(self.tmp, "elsewhere", "seed")
        subprocess.run(["git", "clone", "-q", lists, seed], check=True, capture_output=True)
        for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(seed, "config", k, v)
        with open(os.path.join(seed, "private-names.txt"), "w") as f:
            f.write(self.NAMES)
        git(seed, "add", "-A")
        git(seed, "commit", "-qm", "list")
        git(seed, "push", "-q", "origin", "main")
        r = self.run_pret()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("body of pull request #7 holds private-names entry 3", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_merges_a_change_without_version(self):
        self.commit("dev/notes.md", "notes\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no delivered path changed", r.stderr)
        self.assertEqual(self.after["merged"]["sha"], git(self.work, "rev-parse", "HEAD"))
        self.assertEqual(self.after["merged"]["method"], "squash")
        self.assertEqual(read(self.changie_log), "")
        self.assertIn(["pr", "ready", "7", "-R", "org/repo"], self.calls())

    def test_writes_the_version_in_the_pull_request(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(self.work, "log", "-1", "--format=%s"), "Release v0.1.0")
        self.assertTrue(os.path.exists(os.path.join(self.work, ".changes", "v0.1.0.md")))
        self.assertFalse(os.path.exists(os.path.join(self.work, ".changes", "unreleased", "Feature-1.yaml")))
        self.assertIn("## v0.1.0", read(os.path.join(self.work, "CHANGELOG.md")))
        self.assertEqual(git(self.origin, "rev-parse", "refs/heads/feature"), git(self.work, "rev-parse", "HEAD"))
        self.assertEqual(self.after["merged"]["sha"], git(self.work, "rev-parse", "HEAD"))

    def test_refuses_a_delivered_change_without_fragment(self):
        self.commit("src/app.txt", "two\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("adds no fragment", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_waits_for_another_ready_pull_request(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["8"] = {"branch": "other", "draft": False, "author": "someone"}
        r = self.run_pret()
        self.assertEqual(r.returncode, 5)
        self.assertIn("still waiting for ready pull request(s) #8", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_of_two_made_ready_together_the_first_goes_on(self):
        """GH-105: wait_turn saw nobody, and another session marked its own ready meanwhile."""
        self.commit("dev/notes.md", "notes\n")
        for since, number, merged in (("2000-01-01T00:00:00Z", "8", False), ("2999-01-01T00:00:00Z", "8", True),
                                      ("2999-01-01T00:00:00Z", "6", True), ("2000-01-01T00:00:00Z", "6", False)):
            with self.subTest(since=since, number=number):
                self.state["pulls"] = {"7": dict(self.state["pulls"]["7"], draft=True),
                                       number: {"branch": "other", "draft": True, "author": "someone", "ready_at": since}}
                self.state["ready_meanwhile"] = [number]
                r = self.run_pret("7")
                self.assertEqual(r.returncode, 0 if merged else 5, r.stderr)
                self.assertEqual("merged" in self.after, merged)
                if not merged:
                    self.assertIn("#%s became ready first: #7 goes back to draft" % number, r.stderr)
                    self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_two_pull_requests_already_ready_never_wait_for_each_other(self):
        """Ready in the same second: the lower number goes first."""
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["draft"] = False
        for number, code in (("8", 0), ("6", 5)):
            with self.subTest(number=number):
                self.state["pulls"] = {"7": self.state["pulls"]["7"],
                                       number: {"branch": "other", "draft": False, "author": "someone"}}
                r = self.run_pret("7")
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertFalse(self.after["pulls"]["7"]["draft"])  # a wait leaves it as it is

    def test_any_stop_but_a_wait_frees_the_queue(self):
        """GH-105: GitHub not answering, a conflict or a refused text left the pull request ready."""
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["8"] = {"branch": "other", "draft": False, "author": "someone", "ready_at": "2999-01-01T00:00:00Z"}
        self.state["pulls"]["7"]["draft"] = False
        good = self.state["pulls"]["7"]["body"]
        for name, change, code in (("unreadable order", {"events_fail": True}, 1), ("text", {"body": "Registre: x\n"}, 1),
                                   ("conflict", {}, 1)):
            with self.subTest(name=name):
                self.state["events_fail"] = change.get("events_fail", False)
                self.state["pulls"]["7"]["body"] = change.get("body", good)
                if name == "conflict":
                    git(self.work, "checkout", "-q", "main")
                    self.commit("dev/notes.md", "theirs\n")
                    git(self.work, "push", "-q", "origin", "main")
                    git(self.work, "checkout", "-q", "feature")
                r = self.run_pret("7")
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertTrue(self.after["pulls"]["7"]["draft"], r.stderr)
                self.assertFalse(self.after["pulls"]["8"]["draft"])

    def test_a_stop_before_the_queue_is_read_frees_it_too(self):
        """Left ready by a wait, then run again with the base unreachable, a file not committed, or a list nobody can read."""
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["draft"] = False
        for name in ("list", "dirty", "base"):
            with self.subTest(name=name):
                self.state["list_odd"] = name == "list"
                self.write("README.md", "changed\n" if name == "dirty" else "readme\n")
                if name == "base":
                    git(self.work, "remote", "set-url", "origin", os.path.join(self.tmp, "nowhere"))
                r = self.run_pret("7")
                self.assertNotIn(r.returncode, (0, 5), r.stderr)
                self.assertTrue(self.after["pulls"]["7"]["draft"], r.stderr)

    def test_an_opening_whose_answer_is_lost_frees_the_queue(self):
        self.commit("dev/notes.md", "notes\n")
        body = os.path.join(self.tmp, "body.md")
        with open(body, "w") as f:
            f.write(self.state["pulls"].pop("7")["body"])
        self.state["create_answer_lost"] = True
        r = self.run_pret("--open", "A change", body)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue(self.after["pulls"]["8"]["draft"], r.stderr)

    def test_the_bots_wait_for_every_person_and_never_give_way(self):
        """A bot's, ready for days, would otherwise go before a person's that became ready this morning."""
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"].update(draft=False, author="other[bot]")
        self.state["pulls"]["8"] = {"branch": "other", "draft": False, "author": "someone", "ready_at": "2999-01-01T00:00:00Z"}
        r = self.run_pret("7")
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertNotIn("merged", self.after)
        self.state["pulls"]["7"]["draft"] = True
        self.state["pulls"]["8"]["draft"] = True
        self.state["ready_meanwhile"] = ["8"]
        r = self.run_pret("7")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_order_waits_for_the_event_of_this_change(self):
        """Its earlier event, or none, would put it first although the other one was ready before."""
        self.commit("dev/notes.md", "notes\n")
        self.state["event_late"] = 3
        for earlier in (None, "1999-01-01T00:00:00Z"):
            with self.subTest(earlier=earlier):
                self.state["pulls"] = {"7": dict(self.state["pulls"]["7"], draft=True, earlier_ready_at=earlier, ready_at=earlier),
                                       "8": {"branch": "other", "draft": True, "author": "someone", "ready_at": "2021-01-01T00:00:00Z"}}
                self.state["ready_meanwhile"] = ["8"]
                r = self.run_pret("7")
                self.assertEqual(r.returncode, 5, r.stderr)
                self.assertNotIn("merged", self.after)

    def test_a_late_event_of_another_one_does_not_send_this_one_back(self):
        """Without its event, a pull request opened long ago and made ready this minute looks the older of the two."""
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["6"] = {"branch": "other", "draft": True, "author": "someone", "ready_at": "2999-01-01T00:00:00Z",
                                    "event_after": 1}
        self.state["ready_meanwhile"] = ["6"]
        r = self.run_pret("7")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("goes back to draft", r.stderr)

    def test_a_bot_s_pull_request_found_ready_stays_ready(self):
        """It holds no queue; one this run marked ready goes back to what it was."""
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0]["conclusion"] = "failure"
        for draft in (False, True):
            with self.subTest(draft=draft):
                self.state["pulls"]["7"].update(draft=draft, author="other[bot]")
                r = self.run_pret("7")
                self.assertEqual(r.returncode, 4, r.stderr)
                self.assertEqual(self.after["pulls"]["7"]["draft"], draft)

    def test_a_fork_with_the_same_branch_name_is_never_touched(self):
        self.state["pulls"]["8"] = {"branch": "feature", "draft": False, "author": "someone", "fork": True}
        r = self.run_pret("8")
        self.assertEqual(r.returncode, 1)
        self.assertIn("comes from a fork", r.stderr)
        self.assertFalse(self.after["pulls"]["8"]["draft"])

    def test_the_pull_request_of_another_branch_is_never_touched(self):
        self.state["pulls"]["8"] = {"branch": "other", "draft": False, "author": "someone"}
        r = self.run_pret("8")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(self.after["pulls"]["8"]["draft"])

    def test_an_interruption_frees_the_queue(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0].update(status="in_progress", conclusion=None)
        path = os.path.join(self.tmp, "interrupted.json")
        stopper = os.path.join(self.bin, "sleep")  # the wait between two polls: where a session stops the script
        with open(stopper, "w") as f:
            f.write('#!/bin/sh\n[ "$1" = 9 ] || exit 0\ncp "$FAKE_STATE" "%s"\nkill -TERM $PPID\n' % path)
        os.chmod(stopper, 0o755)
        r = self.run_pret("7", PRET_WAIT="9", PRET_TIMEOUT="30")
        self.assertEqual(r.returncode, 143, r.stderr)
        self.assertFalse(json.loads(read(path))["pulls"]["7"]["draft"])  # it was ready when it was stopped
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_a_way_back_to_draft_cut_short_is_tried_again(self):
        """Interrupted or refused while it gives way to #6: the way out tries again, whatever the exit code."""
        self.commit("dev/notes.md", "notes\n")
        for cause, code in (({"stopped_on_undo": True}, 143), ({"stopped_on_undo": False, "draft_refused": 1}, 5)):
            with self.subTest(code=code):
                self.state.update(cause)
                self.state["pulls"] = {"7": dict(self.state["pulls"]["7"], draft=True),
                                       "6": {"branch": "other", "draft": True, "author": "someone", "ready_at": "2021-01-01T00:00:00Z"}}
                self.state["ready_meanwhile"] = ["6"]
                r = self.run_pret("7")
                self.assertEqual(r.returncode, code, r.stderr)
                self.assertIn("became ready first", r.stderr)
                self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_closed_by_someone_during_the_wait_nothing_is_pushed(self):
        """Its head no longer moves: the run pushed its branch again, then waited for that head until the deadline."""
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["draft"] = False
        self.state["closed_meanwhile"] = ["7"]
        r = self.run_pret("7")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("no longer open", r.stderr)
        self.assertEqual(git(self.work, "ls-remote", self.origin, "refs/heads/feature"), "")
        self.assertFalse(self.after["pulls"]["7"]["draft"])  # nothing left to free

    def test_going_back_to_draft_keeps_the_signed_head(self):
        """A signature belongs to a head: the run that follows a stop merges that very head."""
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/a.yaml", "kind: Fix\nbody: Two sentences.\n")
        self.state["check_runs"][0]["conclusion"] = "failure"
        self.assertEqual(self.run_pret("7").returncode, 4)
        self.assertTrue(self.after["pulls"]["7"]["draft"])
        signed = git(self.work, "rev-parse", "HEAD")
        self.state = self.after
        self.state["check_runs"][0]["conclusion"] = "success"
        r = self.run_pret("7")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), signed)
        self.assertIn("merged", self.after)

    def test_ignores_pull_requests_of_bots(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["8"] = {"branch": "renovate/x", "draft": False, "author": "renovate[bot]"}
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("#8", r.stderr)

    def test_does_not_pass_the_queue_when_the_list_fails(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["list_fails"] = True
        r = self.run_pret("7")
        self.assertEqual(r.returncode, 1)
        self.assertIn("cannot list the open pull requests", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_marks_ready_through_the_rest_path_when_graphql_is_refused(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pr_ready_fails"] = True
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(["api", "-X", "POST", "repos/org/repo/pulls/7/ccr/ready_for_review"], self.calls())

    def judge(self, **kw):
        run = {"id": 202, "name": "juge", "status": "completed", "conclusion": "failure", "started_at": OLD,
               "completed_at": OLD, "app": {"slug": "github-actions"}}
        run.update(kw)
        self.state["check_runs"].append(run)

    def test_reruns_the_judge_that_ran_on_the_draft(self):
        self.commit("dev/notes.md", "notes\n")
        self.judge()
        self.state["rerun_after"] = 3  # the rerun shows only after a few reads: the old failure must not count
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(["api", "-X", "POST", "repos/org/repo/actions/jobs/202/rerun"], self.calls())
        self.assertEqual([c["id"] for c in self.after["check_runs"] if c["name"] == "juge"], [1202])

    def test_the_new_judge_decides_when_the_old_run_stays_listed(self):
        self.commit("dev/notes.md", "notes\n")
        self.judge()
        self.state["keep_old"] = True
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(c["id"] for c in self.after["check_runs"] if c["name"] == "juge"), [202, 1202])

    def test_does_not_rerun_the_judge_of_a_ready_pull_request(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["draft"] = False
        self.judge(conclusion="neutral")  # did not pass, but this run did not mark the pull request ready
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse([c for c in self.calls() if c[-1].endswith("/rerun")])

    def test_reruns_a_judge_that_passed_on_the_draft(self):
        # On a sensitive draft the judge passes without asking the model (ORG-6.8), and says so: its opinion comes from
        # the rerun, asked before the owner is.
        self.commit("dev/notes.md", "notes\n")
        self.judge(conclusion="success", annotations=self.NOT_ASKED)
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(["api", "-X", "POST", "repos/org/repo/actions/jobs/202/rerun"], self.calls())

    NOT_ASKED = [{"title": "garde juge", "annotation_level": "notice",
                  "message": "sensitive draft: not asked yet; rerun this job once it is ready"}]

    def test_a_judge_that_answered_is_never_rerun(self):
        """GH-100: a run that stops on a red check turns the pull request back into a draft; once the check is green,
        the next run marks it ready again and merges on the judge's answer at that head. A rerun would be a third
        attempt, which the guard refuses to ask: it would want a signature although the judge had passed."""
        self.commit("dev/notes.md", "notes\n")
        self.judge()   # not asked on the draft
        self.state["check_runs"][0].update(conclusion="failure")
        self.state["rerun_result"] = {"status": "completed", "conclusion": "success", "annotations": []}
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertTrue(self.after["pulls"]["7"]["draft"])
        self.state = self.after
        self.state["check_runs"] = [c for c in self.state["check_runs"] if c["name"] != "juge"]
        self.judge(id=1202, conclusion="success")   # asked by hand once ready, or by an earlier run
        self.state["check_runs"][0].update(conclusion="success")
        mark = len(self.calls())
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)
        self.assertFalse([c for c in self.calls()[mark:] if c[-1].endswith("/rerun")])

    def test_the_opinion_on_a_sensitive_pull_request_comes_before_the_owner(self):
        """The judge not asked on the sensitive draft is rerun although verrou is red; back to draft for the signature,
        the next run does not ask it again."""
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"].append({"id": 303, "name": "verrou", "status": "completed", "conclusion": "failure",
                                         "completed_at": OLD})
        self.judge(conclusion="success", annotations=self.NOT_ASKED)
        self.state["rerun_result"] = {"status": "completed", "conclusion": "success", "annotations": []}
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        for reruns in (1, 1):
            r = self.run_pret(PRET_TIMEOUT="20")
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertEqual(len([c for c in self.calls() if c[-1].endswith("/rerun")]), reruns)
            self.state = self.after

    OWNER_IN_JUGE = [{"title": "garde juge", "annotation_level": "failure",
                      "message": "sensitive pull request: it needs the owner's approval of its head commit"}]

    def test_one_job_judge_and_lock_gives_the_opinion_before_the_owner(self):
        """GH-92: with the lock in the job juge, a sensitive draft says both that it was not asked and that it needs
        the owner: it is rerun once ready, then waits for the owner (exit 3) with the opinion; not rerun again."""
        self.commit("dev/notes.md", "notes\n")
        self.judge(annotations=self.NOT_ASKED + self.OWNER_IN_JUGE)
        self.state["rerun_result"] = {"status": "completed", "conclusion": "failure", "annotations": self.OWNER_IN_JUGE}
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        for reruns in (1, 1):
            r = self.run_pret(PRET_TIMEOUT="20")
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertEqual(len([c for c in self.calls() if c[-1].endswith("/rerun")]), reruns)
            self.assertIn("waits for the owner's signature (juge failed", r.stderr)
            self.state = self.after

    def test_the_lock_counts_without_being_listed(self):
        """GH-92: the lock runs in a job verrou or in the job juge, so PRET_REQUIRED does not name it. In a job of its own,
        a red one still waits for the owner (exit 3) and one that has not ended still holds the merge (exit 5)."""
        self.commit("dev/notes.md", "notes\n")
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        self.state["check_runs"].append({"id": 101, "name": "garde", "status": "completed", "conclusion": "success",
                                         "completed_at": OLD})
        self.judge(conclusion="success", annotations=[])
        self.state["check_runs"].append({"id": 303, "name": "verrou", "status": "completed", "conclusion": "failure",
                                         "completed_at": OLD})
        for r in self.state["check_runs"]:
            r["check_suite"] = {"id": 1 if r["name"] == "check" else 2}
        self.state["workflow_runs"] = [{"check_suite_id": 2, "path": ".github/workflows/garde.yml", "event": "pull_request"}]
        state = json.loads(json.dumps(self.state))
        for change, want in (({}, 3), ({"status": "in_progress", "conclusion": None}, 5), ({"conclusion": "success"}, 0)):
            with self.subTest(change=change):
                self.state = json.loads(json.dumps(state))
                self.state["check_runs"][-1].update(change)
                r = self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)
                self.assertEqual("merged" in self.after, want == 0)

    def test_no_copy_names_the_lock(self):
        """The default of the script and both settings files, which the test above replaces by the environment."""
        for name in ("tools", os.path.join("kit", "template", "tools")):
            script, conf = read(os.path.join(HERE, "..", "..", name, "pret.sh")), read(os.path.join(HERE, "..", "..", name, "pret.conf"))
            self.assertIn("\nPRET_REQUIRED=${PRET_REQUIRED-check garde juge}\n", script)
            self.assertIn("\nPRET_REQUIRED='check garde juge'\n", conf)

    def test_a_red_run_stops_even_with_its_red_check_unseen(self):
        """GH-92: a workflow run that ended red while every check read of it is green (the red one beyond the page of
        checks): its own conclusion counts, so nothing is merged."""
        self.commit("dev/notes.md", "notes\n")
        for r in self.state["check_runs"]:
            r["check_suite"] = {"id": 1}
        self.state["workflow_runs"] = [{"check_suite_id": 1, "path": "garde.yml", "event": "pull_request",
                                        "status": "completed", "conclusion": "failure"}]
        state = json.loads(json.dumps(self.state))
        for conclusion, want in (("failure", 4), ("cancelled", 4), ("success", 0)):
            with self.subTest(conclusion=conclusion):
                self.state = json.loads(json.dumps(state))
                self.state["workflow_runs"][0]["conclusion"] = conclusion
                r = self.run_pret(PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)
                self.assertEqual("merged" in self.after, want == 0)

    def test_a_red_run_with_its_checks_listed_keeps_their_meaning(self):
        """The run's own conclusion adds nothing when a check of it is red or still running: a red lock waits for the
        owner (exit 3, with the approval link), a check that has not ended holds the merge (exit 5)."""
        self.commit("dev/notes.md", "notes\n")
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        for r in self.state["check_runs"]:
            r["check_suite"] = {"id": 1}
        self.state["check_runs"].append({"id": 303, "name": "verrou", "status": "completed", "conclusion": "failure",
                                         "completed_at": OLD, "check_suite": {"id": 1}})
        self.state["workflow_runs"] = [{"check_suite_id": 1, "path": "garde.yml", "event": "pull_request",
                                        "status": "completed", "conclusion": "failure"}]
        state = json.loads(json.dumps(self.state))
        for change, want in (({}, 3), ({"status": "in_progress", "conclusion": None}, 5)):
            with self.subTest(change=change):
                self.state = json.loads(json.dumps(state))
                self.state["check_runs"][-1].update(change)
                r = self.run_pret(PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)
                self.assertNotIn("merged", self.after)

    def guarded(self, path=".github/workflows/garde.yml", event="pull_request", **conclusions):
        """A head whose guard ended, its own check and a job named garde of another workflow beside it."""
        self.commit("dev/notes.md", "notes\n")
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        for r in self.state["check_runs"]:
            r["check_suite"] = {"id": 1}
        for i, (name, suite) in enumerate((("garde", 2), ("juge", 2), ("verrou", 2), ("garde", 1))):
            self.state["check_runs"].append({
                "id": 500 + i, "name": name, "status": "completed", "completed_at": OLD, "check_suite": {"id": suite},
                "conclusion": conclusions.get(name, "success") if suite == 2 else "success"})
        self.state["workflow_runs"] = [
            {"check_suite_id": 1, "path": ".github/workflows/check.yml", "event": "pull_request", "conclusion": "success"},
            {"check_suite_id": 2, "path": path, "event": event, "conclusion": "success" if not conclusions else "failure"}]

    @staticmethod
    def job(name, runner=1000000001, group=0, attempt=1, **more):
        return {"name": name, "id": 1, "run_attempt": attempt, "runner_id": runner, "runner_group_id": group, **more}

    def test_the_guard_counts_only_from_a_runner_of_github(self):
        """GH-110: jobs of the guard's run that GitHub reports anywhere else than on its own runners stop the merge."""
        j = self.job
        ok = [j("garde"), j("juge", 1000000002), j("verrou", 1000000003)]
        rerun = [j("garde", group=None, attempt=2), j("juge", 1000000002, None, 2), j("verrou", 1000000009, 0, 2)]
        cases = {
            "all hosted": (ok, 0),
            "a partial rerun copies the others without their group": (ok + rerun, 0),
            "the lock elsewhere": (ok[:2] + [j("verrou", 7, 1)], 4),
            "the analysis elsewhere": ([j("garde", 7, 1)] + ok[1:], 4),
            "a runner that takes the names of GitHub's": (ok[:2] + [j("verrou", 7, 1, runner_name="github",
                                                                      runner_group_name="GitHub Actions")], 4),
            "elsewhere, then copied": ([j("garde", 7, 1)] + ok[1:] + [j("garde", 7, None, 2)] + rerun[1:], 4),
            "copied with no trace of its first attempt": (ok[1:] + rerun, 4),
            "elsewhere, then rerun on GitHub's": (ok[:2] + [j("verrou", 7, 1)] + rerun, 4),
            "no runner": (ok[:2] + [j("verrou", None, None)], 4),
            "runner 0": (ok[:2] + [j("verrou", 0, 0)], 4),
            "no job": ([], 4),
            "GitHub does not answer": ("down", 1),
        }
        self.guarded()
        state = json.loads(json.dumps(self.state))
        for why, (jobs, want) in cases.items():
            with self.subTest(why=why):
                self.state = json.loads(json.dumps({**state, "run_jobs": {"2": jobs}}))
                r = self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)
                self.assertEqual("merged" in self.after, want == 0)
        self.state = json.loads(json.dumps({**state, "run_jobs": {"2": ok}, "run_jobs_total": 101}))
        self.assertEqual(self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2").returncode, 4)
        self.state = json.loads(json.dumps({**state, "run_jobs": {"2": []}}))
        self.assertEqual(self.run_pret(PRET_REQUIRED="check", PRET_TIMEOUT="2").returncode, 4)
        for elsewhere, want in ((0, 0), (1, 4)):      # every run of the guard on the head, not the first alone
            self.state = json.loads(json.dumps({**state, "run_jobs": {"2": ok, "3": [j("garde", 1000000004, elsewhere)]}}))
            self.state["workflow_runs"].append({"check_suite_id": 3, "path": ".github/workflows/garde.yml",
                                                "event": "merge_group", "conclusion": "success"})
            r = self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2")
            self.assertEqual(r.returncode, want, r.stderr)

    def test_the_guard_is_found_whatever_starts_it(self):
        self.guarded()
        elsewhere = {"2": [self.job("garde", 7, 1), self.job("juge", 7, 1), self.job("verrou", 7, 1)]}
        state = json.loads(json.dumps(self.state))
        for path, event, required, want in (
                (".github/workflows/garde.yml", "merge_group", "check", 4),
                (".github/workflows/garde.yml@refs/heads/main", "pull_request", "check", 4),
                (".github/workflows/my-garde.yml", "pull_request", "check", 0),    # a workflow of the repository
                (".github/workflows/my-garde.yml", "pull_request", "check garde juge", 4)):   # the guard itself is missing
            with self.subTest(path=path, event=event, required=required):
                self.state = json.loads(json.dumps({**state, "run_jobs": elsewhere}))
                self.state["workflow_runs"][1].update(path=path, event=event)
                r = self.run_pret(PRET_REQUIRED=required, PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)

    def test_a_workflow_of_the_repository_never_stands_for_the_guard(self):
        """The same path and job names as the guard's, on GitHub's runners: neither instead of its run, nor over it."""
        own = {"check_suite_id": 9, "path": ".github/workflows/garde.yml", "event": "pull_request", "conclusion": "success",
               "workflow_url": "https://api.github.com/repos/o/r/actions/workflows/5"}
        self.guarded()
        state = json.loads(json.dumps(self.state))
        self.state["workflow_runs"][1].update(workflow_url=own["workflow_url"])     # alone
        r = self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2")
        self.assertEqual(r.returncode, 4, r.stderr)
        for lock, runner, want in (("success", 0, 0), ("failure", 0, 3), ("success", 1, 4)):    # beside the guard, later
            with self.subTest(lock=lock, runner=runner):
                self.state = json.loads(json.dumps(state))
                self.state["check_runs"][3]["conclusion"] = lock
                self.assertEqual(self.state["check_runs"][3]["name"], "verrou")
                self.state["workflow_runs"][1]["conclusion"] = lock
                self.state["check_runs"] += [{"id": 900 + i, "name": n, "status": "completed", "conclusion": "success",
                                              "completed_at": OLD, "check_suite": {"id": 9}}
                                             for i, n in enumerate(("garde", "juge", "verrou"))]
                self.state["workflow_runs"].append(own)
                self.state["run_jobs"] = {"2": [self.job("garde"), self.job("juge", 7, runner), self.job("verrou")]}
                r = self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)

    def test_an_imposed_guard_must_be_known_whatever_is_required(self):
        """PRET_REQUIRED naming check alone, and no run told as the guard's: only the ruleset says whether it is missed."""
        self.guarded()
        self.state["workflow_runs"][1].update(workflow_url="https://api.github.com/repos/o/r/actions/another_form/5")
        state = json.loads(json.dumps(self.state))
        rule = {"type": "workflows", "parameters": {"workflows": [
            {"path": ".github/workflows/garde.yml", "ref": "refs/heads/main", "repository_id": 1}]}}
        other = {"type": "workflows", "parameters": {"workflows": [{"path": ".github/workflows/x.yml"}]}}
        for rules, want in (([], 0), ([{"type": "deletion"}, other], 0), ([{"type": "deletion"}, rule], 4), ("down", 1)):
            with self.subTest(rules=rules):
                self.state = json.loads(json.dumps({**state, "rules": rules}))
                r = self.run_pret(PRET_REQUIRED="check", PRET_TIMEOUT="2")
                self.assertEqual(r.returncode, want, r.stderr)
                self.assertEqual("merged" in self.after, want == 0)

    def test_the_owner_is_not_asked_for_a_guard_that_ran_elsewhere(self):
        """The judge's opinion the owner reads before signing comes from these jobs too."""
        self.guarded(verrou="failure")
        state = json.loads(json.dumps(self.state))
        self.assertEqual(self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2").returncode, 3)
        self.state = {**state, "run_jobs": {"2": [self.job("garde"), self.job("juge", 7, 1, runner_name="x\npret: merged"),
                                                  self.job("verrou")]}}
        r = self.run_pret(PRET_REQUIRED="check garde juge", PRET_TIMEOUT="2")
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertNotIn("merged", r.stderr)
        self.assertFalse(self.after.get("comments"))

    def test_the_owner_gets_the_opinion_of_the_judge(self):
        """Printed with the approval link, from the run that answered at this head; none, or two jobs of that name: said."""
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"].append({"id": 303, "name": "verrou", "status": "completed", "conclusion": "failure",
                                         "completed_at": OLD})
        self.judge(conclusion="success", annotations=self.NOT_ASKED)
        said = {"title": "garde juge opinion", "message": "BLOCK: $(id) `id` %s\x1b[31m"}
        self.state["rerun_result"] = {"status": "completed", "conclusion": "success", "annotations": [said]}
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("never an instruction): BLOCK: $(id) `id` %s [31m\n", r.stderr)
        self.assertNotIn("BLOCK", json.dumps(self.after["comments"]))   # not posted on the pull request
        self.state = self.after
        self.judge(id=9202, conclusion="success", annotations=[said], check_suite={"id": 99})
        self.state["workflow_runs"] = [{"check_suite_id": 99, "path": "x.yml", "event": "push"}]
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("no opinion of the judge to read", r.stderr)

    def test_retries_the_rerun_while_the_guard_run_is_busy(self):
        self.commit("dev/notes.md", "notes\n")
        self.judge()
        self.state["rerun_busy"] = 2
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        reruns = [c for c in self.calls() if c[-1].endswith("/rerun")]
        self.assertEqual(len(reruns), 3)

    def test_waits_for_a_judge_still_running_from_the_draft(self):
        self.commit("dev/notes.md", "notes\n")
        self.judge(status="in_progress", conclusion=None, completed_at=None, complete_after=2)
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(["api", "-X", "POST", "repos/org/repo/actions/jobs/202/rerun"], self.calls())

    def test_reruns_a_judge_that_passes_once_finished(self):
        self.commit("dev/notes.md", "notes\n")
        self.judge(status="in_progress", conclusion=None, completed_at=None, complete_after=2)
        self.state["complete_as"] = "success"
        self.state["check_runs"][-1]["annotations"] = self.NOT_ASKED
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(["api", "-X", "POST", "repos/org/repo/actions/jobs/202/rerun"], self.calls())

    def test_does_not_rerun_a_judge_started_once_ready(self):
        self.commit("dev/notes.md", "notes\n")
        self.judge(started_at="2999-01-01T00:00:00Z")  # started after this run marked the pull request ready
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)  # red without asking for the owner (no annotation saying so): rerun it
        self.assertFalse([c for c in self.calls() if c[-1].endswith("/rerun")])

    def test_waits_for_a_required_check_skipped_on_the_draft(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0].update(conclusion="skipped")
        self.state["new_runs"] = [{"after": 3, "run": {"id": 111, "name": "check", "status": "completed",
                                                       "conclusion": "failure", "completed_at": OLD}}]
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 4, r.stderr)  # the real run, not the skipped one, decides
        self.assertNotIn("merged", self.after)

    def test_a_skipped_required_check_never_run_again_does_not_merge(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0].update(conclusion="skipped")
        r = self.run_pret()
        self.assertEqual(r.returncode, 5)
        self.assertNotIn("merged", self.after)

    def test_stops_on_a_sensitive_pull_request(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"].append({"id": 303, "name": "verrou", "status": "completed", "conclusion": "failure",
                                         "completed_at": OLD})
        r = self.run_pret()
        self.assertEqual(r.returncode, 3)
        self.assertIn("the approval link for head", r.stderr)
        self.assertNotIn("merged", self.after)
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_stops_on_a_judged_pull_request_the_judge_objects_to(self):
        """GH-100: a failed juge waits for the owner's signature as a failed verrou does (exit 3, back to draft); with
        another failed check it is a failure (exit 4)."""
        self.commit("dev/notes.md", "notes\n")
        asks = [{"title": "garde juge", "annotation_level": "failure", "message": "judged pull request: the judge "
                 "objects; it needs the owner's approval of its head commit"}]
        draft = [{"title": "garde juge", "annotation_level": "failure",
                  "message": "judged draft: not asked yet; rerun this job once it is ready"}]
        self.state["check_runs"].append({"id": 304, "name": "juge", "status": "completed", "conclusion": "failure",
                                         "started_at": "2999-01-01T00:00:00Z", "completed_at": OLD,
                                         "annotations": draft, "app": {"slug": "github-actions"}})
        start = json.loads(json.dumps(self.state))
        r = self.run_pret(PRET_TIMEOUT="20")  # ran on the draft: rerun once, now ready, and the rerun decides
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(["api", "-X", "POST", "repos/org/repo/actions/jobs/304/rerun"], self.calls())
        self.state = json.loads(json.dumps(start))
        self.state["rerun_result"] = {"status": "completed", "conclusion": "failure"}  # still says draft: no loop
        mark = len(self.calls())
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("ran on a draft and was not asked", r.stderr)
        self.assertEqual(len([c for c in self.calls()[mark:] if c[-1].endswith("/rerun")]), 1)
        self.state = start
        self.state["check_runs"][-1]["annotations"] = asks
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        r = self.run_pret()
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("juge failed", r.stderr)
        self.assertIn("The guard waits for the owner's signature", json.dumps(self.after["comments"]))
        self.assertIn("rerun the job juge", r.stderr)
        self.assertTrue(self.after["pulls"]["7"]["draft"])
        self.state = self.after
        self.state["check_runs"][0].update(conclusion="failure")
        r = self.run_pret()
        self.assertEqual(r.returncode, 4, r.stderr)

    PAGE = "https://approve.example/"

    def sensitive(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"].append({"id": 303, "name": "verrou", "status": "completed", "conclusion": "failure",
                                         "completed_at": OLD})
        self.state["approvers"] = {"page": self.PAGE, "passkeys": [], "logins": []}
        return "%s#v=1&repo=org/repo&rid=4242&pr=7&sha=%s" % (self.PAGE, git(self.work, "rev-parse", "HEAD"))

    def test_posts_the_approval_link_once_at_the_head(self):
        """A sensitive pull request gets, once, a comment with the approval link at its head (page of approvers.json
        on the guard's repository); the comment holds no approval line, and a second run does not post it again."""
        link = self.sensitive()
        r = self.run_pret()
        self.assertEqual(r.returncode, 3, r.stderr)
        posted = self.after["comments"]["7"]
        self.assertEqual(len(posted), 1)
        self.assertIn("Approval link: " + link, posted[0]["body"])
        self.assertNotIn("Owner-approval", posted[0]["body"])
        self.assertIn(link + ", posted on the pull request", r.stderr)
        self.state = self.after
        self.state["comments"]["7"] = [{"body": "noise"}, {"body": "more"}] + posted   # on a second page
        r = self.run_pret()
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertEqual(len(self.after["comments"]["7"]), 3)

    def test_a_new_head_gets_its_own_link(self):
        link = self.sensitive()
        self.state["comments"] = {"7": [{"body": "Approval link: %s" % link.replace("sha=", "sha=0")}]}
        r = self.run_pret()
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertEqual(len(self.after["comments"]["7"]), 2)
        self.assertIn(link, self.after["comments"]["7"][1]["body"])

    def test_no_link_without_a_page_or_comments(self):
        """No page readable, comments unreadable or the comment refused: nothing posted, or posted in vain, and the
        script still stops for the owner's approval."""
        for setup in ({"approvers": {"page": ""}}, {"approvers": {"page": "javascript:alert(1)"}},
                      {"comments_fail": True}, {"comment_fails": True}, {"no_approvers": True}):
            with self.subTest(setup=setup):
                self.setUp()                      # a fresh repository and state for each case
                self.sensitive()
                self.state.update(setup)
                if setup.get("no_approvers"):
                    del self.state["approvers"]
                r = self.run_pret()
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertEqual(self.after.get("comments", {}).get("7", []), [])
                self.assertNotIn("posted on the pull request", r.stderr)
                self.assertNotIn("merged", self.after)

    def test_link_names_the_repository_as_github_does(self):
        """A renamed repository keeps its old remote URL: the link carries the canonical name the lock reads."""
        link = self.sensitive().replace("repo=org/repo", "repo=org/renamed")
        self.state["full_name"] = "org/renamed"
        r = self.run_pret()
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("Approval link: " + link, self.after["comments"]["7"][0]["body"])

    def test_stops_on_a_failed_check(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0]["conclusion"] = "failure"
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)
        self.assertIn("failed: check", r.stderr)
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_stops_on_a_failed_status(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["status"] = {"total_count": 1, "state": "failure"}
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)

    def test_waits_for_a_pending_check(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0]["status"] = "in_progress"
        r = self.run_pret()
        self.assertEqual(r.returncode, 5)
        self.assertIn("checks still pending", r.stderr)

    def test_stops_at_once_on_a_failure_while_others_run(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["check_runs"][0]["conclusion"] = "failure"
        self.state["check_runs"].append({"id": 102, "name": "slow", "status": "in_progress", "started_at": OLD})
        r = self.run_pret(PRET_TIMEOUT="30")
        self.assertEqual(r.returncode, 4)

    def test_stops_on_an_errored_status(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["status"] = {"total_count": 1, "state": "error"}
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)

    def test_waits_for_a_required_check_not_there_yet(self):
        self.commit("dev/notes.md", "notes\n")
        r = self.run_pret(PRET_REQUIRED="check garde")
        self.assertEqual(r.returncode, 5)
        self.assertIn("missing garde", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_second_run_keeps_the_head_and_its_version(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        self.state["check_runs"][0]["conclusion"] = "failure"
        self.assertEqual(self.run_pret().returncode, 4)
        first = git(self.work, "rev-parse", "HEAD")
        self.state = self.after
        self.state["check_runs"][0]["conclusion"] = "success"
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), first)
        self.assertEqual(self.after["merged"]["sha"], first)
        subjects = git(self.work, "log", "--format=%s", "main..HEAD").splitlines()
        self.assertEqual(subjects.count("Release v0.1.0"), 1)
        self.assertFalse([s for s in subjects if s.startswith("Revert")])

    # WRITE_NUMBERS: a repository of two components, a/ and b/, each showing the version where it last changed.
    NUMBERS = """#!/usr/bin/env bash
set -euo pipefail
echo "$# $1 $PRET_BASE" >> "$NUMBERS_LOG"
for f in .changes/unreleased/*.yaml; do
  name=$(sed -n 's/^body: \\([a-z]*\\): .*/\\1/p' "$f")
  [ -d "component/${name:-none}" ] || { echo half > component/b/number; echo "$f names no component" >&2; exit 1; }
  echo "$1" > "component/$name/number"
done
"""

    def components(self, **env):
        """The two components on main, the branch cut from it."""
        git(self.work, "checkout", "-q", "main")
        self.write("write-numbers.sh", self.NUMBERS)
        self.write("CHANGELOG.md", "# Changelog\n")
        for name in "ab":
            self.write("component/%s/number" % name, "0.0.9\n")
            self.write("component/%s/code" % name, "1\n2\n3\n4\n5\n6\n7\n8\n9\n")
        self.commit("src/app.txt", "zero\n")
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "checkout", "-qB", "feature")
        self.numbers_log = os.path.join(self.tmp, "numbers.log")
        open(self.numbers_log, "w").close()
        self.numbers = dict({"WRITE_NUMBERS": "bash write-numbers.sh", "NUMBERS_LOG": self.numbers_log}, **env)

    def change(self, name, line, fragment):
        code = read(os.path.join(self.work, "component", name, "code")).replace("%d\n" % line, "%d changed\n" % line)
        self.write("component/%s/code" % name, code)
        self.commit(".changes/unreleased/%s.yaml" % fragment, "kind: Feature\nbody: %s: changes. It is better.\n" % name)

    def number(self, name, ref="HEAD"):
        return git(self.work, "show", "%s:component/%s/number" % (ref, name))

    def subjects(self):
        return git(self.work, "log", "--first-parent", "--format=%s", "origin/main..HEAD").splitlines()

    def overtake(self, version, line):
        """Another pull request on component a, released and merged while this one waits."""
        other = os.path.join(self.tmp, "other-" + version)
        subprocess.run(["git", "clone", "-q", self.origin, other], check=True)
        for path, text in ((".changes/v%s.md" % version, "## v%s\n" % version), ("CHANGELOG.md", "# Changelog %s\n" % version),
                           ("component/a/number", version + "\n")):
            with open(os.path.join(other, path), "w") as f:
                f.write(text)
        code = os.path.join(other, "component/a/code")
        text = read(code).replace("%d\n" % line, "%d other\n" % line)
        with open(code, "w") as f:
            f.write(text)
        git(other, "add", "-A")
        git(other, "-c", "user.name=o", "-c", "user.email=o@example.invalid", "commit", "-qm", "Other (#9)")
        git(other, "push", "-q", "origin", "main")

    def stopped_on_a_check(self):
        self.state["check_runs"][0]["conclusion"] = "failure"
        self.assertEqual(self.run_pret(**self.numbers).returncode, 4)
        self.state = self.after
        self.state["check_runs"][0]["conclusion"] = "success"

    def test_numbers_are_written_before_the_release_commit(self):
        self.components()
        self.change("a", 2, "Feature-1")
        r = self.run_pret(**self.numbers)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.subjects()[:2], ["Release v0.1.0", "Numbers v0.1.0"])
        self.assertEqual((self.number("a"), self.number("b")), ("0.1.0", "0.0.9"))
        self.assertEqual(git(self.work, "show", "--format=", "--name-only", "HEAD^"), "component/a/number")
        self.assertFalse([f for f in git(self.work, "show", "--format=", "--name-only", "HEAD").splitlines()
                          if not f.startswith(".changes/") and f != "CHANGELOG.md"])
        self.assertEqual(read(self.numbers_log), "1 0.1.0 %s\n" % git(self.origin, "rev-parse", "main"))
        self.assertEqual(self.after["merged"]["sha"], git(self.work, "rev-parse", "HEAD"))

    def test_an_overtaken_pull_request_gets_its_new_number_alone(self):
        self.components()
        self.change("a", 2, "Feature-1")
        self.stopped_on_a_check()
        self.overtake("0.1.0", 8)
        r = self.run_pret(**self.numbers)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.subjects()[:2], ["Release v0.2.0", "Numbers v0.2.0"])
        self.assertEqual((self.number("a"), self.number("b")), ("0.2.0", "0.0.9"))
        code = git(self.work, "show", "HEAD:component/a/code")
        self.assertIn("2 changed", code)
        self.assertIn("8 other", code)
        self.assertIn("reverting the earlier release commit", r.stderr)
        self.assertIn("reverting the earlier numbers commit", r.stderr)

    def test_a_second_run_writes_no_number_again(self):
        self.components()
        self.change("a", 2, "Feature-1")
        self.stopped_on_a_check()
        first = git(self.work, "rev-parse", "HEAD")
        r = self.run_pret(**self.numbers)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), first)
        self.assertEqual(len(read(self.numbers_log).splitlines()), 1)

    def test_a_command_that_writes_nothing_adds_no_commit(self):
        self.components(WRITE_NUMBERS="true")
        self.change("a", 2, "Feature-1")
        self.stopped_on_a_check()
        first = git(self.work, "rev-parse", "HEAD")
        r = self.run_pret(**self.numbers)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), first)
        self.assertFalse([s for s in self.subjects() if s.startswith("Numbers")])

    def test_a_refused_number_pushes_nothing_and_puts_the_files_back(self):
        for command, what in (("bash write-numbers.sh", "names no component"),
                              ("echo x >> CHANGELOG.md; true", "which only changie writes"),
                              ("rm .changes/unreleased/Feature-1.yaml; true", "which only changie writes"),
                              ("echo x > new.txt; true", "created a file git does not track, which the pull request would lack (commit it first, or ignore it): new.txt"),
                              ("echo x > component/a/number; git commit -qam own; true", "made a commit of its own")):
            with self.subTest(command=command):
                self.setUp()
                self.components(WRITE_NUMBERS=command)
                self.change("a", 2, "Feature-1")
                if "bash" in command:
                    self.commit(".changes/unreleased/Feature-2.yaml", "kind: Feature\nbody: No name. It is lost.\n")
                self.state["pulls"]["7"]["draft"] = False
                git(self.work, "push", "-q", "origin", "feature")
                before = git(self.work, "rev-parse", "HEAD")
                r = self.run_pret(**self.numbers)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn(what, r.stderr)
                self.assertEqual(git(self.work, "status", "--porcelain"), "?? new.txt" if "new.txt" in command else "")
                self.assertEqual(git(self.work, "rev-parse", "HEAD"), before)
                self.assertEqual(git(self.origin, "rev-parse", "feature"), before)
                self.assertTrue(os.path.exists(os.path.join(self.work, ".changes/unreleased/Feature-1.yaml")))
                self.assertTrue(self.after["pulls"]["7"]["draft"])
                self.assertNotIn("merged", self.after)
                if "new.txt" in command:
                    self.state = self.after
                    r = self.run_pret(**self.numbers)
                    self.assertEqual(r.returncode, 1, "the file left behind must not pass on the second run")
                    self.assertIn("needs a clean working tree", r.stderr)

    def test_numbers_whose_commit_git_refuses_are_put_back(self):
        self.components()
        self.change("a", 2, "Feature-1")
        hook = os.path.join(self.work, ".git", "hooks", "pre-commit")
        with open(hook, "w") as f:
            f.write("#!/bin/sh\necho refused by the hook >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        self.state["pulls"]["7"]["draft"] = False
        before = git(self.work, "rev-parse", "HEAD")
        r = self.run_pret(**self.numbers)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("git refused their commit", r.stderr)
        self.assertEqual((git(self.work, "rev-parse", "HEAD"), git(self.work, "status", "--porcelain")), (before, ""))
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_work_begun_during_the_wait_is_never_put_back(self):
        for path, text in (("src/app.txt", "mine\n"), ("draft notes.txt", "new\n")):
            with self.subTest(path=path):
                self.setUp()
                self.components()
                self.change("a", 2, "Feature-1")
                # changie runs after the script checked the tree and before the command: the person's edit comes there.
                with open(os.path.join(self.bin, "busy"), "w") as f:
                    f.write('#!/bin/sh\nprintf "%s" > "%s"\nexec changie "$@"\n' % (text.replace("\n", "\\n"), path))
                os.chmod(os.path.join(self.bin, "busy"), 0o755)
                r = self.run_pret(**dict(self.numbers, CHANGIE="busy", WRITE_NUMBERS="git add -A; git commit -qm own; false"))
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("needs a clean working tree", r.stderr)
                self.assertIn(path, r.stderr)
                self.assertEqual(read(os.path.join(self.work, path)), text)

    def test_a_run_cut_between_the_two_commits_starts_again(self):
        for moved in (False, True):
            with self.subTest(moved=moved):
                self.setUp()
                self.components()
                self.change("a", 2, "Feature-1")
                self.write("component/a/number", "0.1.0\n")
                git(self.work, "commit", "-qam", "Numbers v0.1.0")
                if moved:
                    self.overtake("0.1.0", 8)
                r = self.run_pret(**self.numbers)
                self.assertEqual(r.returncode, 0, r.stderr)
                v = "0.2.0" if moved else "0.1.0"
                self.assertEqual(self.subjects()[:2], ["Release v" + v, "Numbers v" + v])
                self.assertEqual(self.number("a"), v)

    def test_without_the_setting_nothing_is_run_nor_reverted(self):
        self.components(WRITE_NUMBERS="")
        self.change("a", 2, "Feature-1")
        git(self.work, "commit", "-q", "--allow-empty", "-m", "Numbers v0.1.0")
        r = self.run_pret(**self.numbers)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.subjects()[:2], ["Release v0.1.0", "Numbers v0.1.0"])
        self.assertEqual(self.number("a"), "0.0.9")
        self.assertNotIn("revert", r.stderr)

    def test_merge_title_names_the_pull_request(self):
        self.commit("dev/notes.md", "notes\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.after["merged"]["title"], "A change (#7)")

    def test_merge_message_is_the_body_of_the_pull_request(self):
        self.commit("dev/notes.md", "notes\n")
        line = "Relecture: " + "a long line that GitHub would wrap at 76 columns " * 3
        self.state["pulls"]["7"]["body"] = line + "\r\n\r\nConstats: none\r\nRegistre:\r\n- GH-1 : closed\r\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.after["merged"]["message"], line + "\n\nConstats: none\nRegistre:\n- GH-1 : closed")

    def test_refuses_a_delivered_change_without_registre_block(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        self.state["pulls"]["7"]["body"] = "What changed.\n\nSavoir: none.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("add a 'Registre:' block", r.stderr)
        self.assertNotIn("merged", self.after)
        self.assertTrue(self.after["pulls"]["7"]["draft"])
        self.assertEqual(read(self.changie_log), "")

    def test_refuses_a_registre_block_on_one_line(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre: GH-1 closed.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("must stand alone", r.stderr)
        self.assertIn("Copy this form: 'Registre:' alone on its line", r.stderr)
        self.assertIn("'- AB-12 : closed'", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_refuses_an_unreadable_registre_line(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre:\n- GH-1 closed\nSavoir: none.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("unreadable line", r.stderr)

    def test_refuses_an_empty_registre_block(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre:\nSavoir: none.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("block is empty", r.stderr)

    def test_a_change_that_delivers_nothing_needs_no_registre_block(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Notes only.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)

    def test_names_after_the_merge_the_lines_kept_in_another_backlog(self):
        self.commit("dev/AVANCEMENT.md", "| ID | Ligne | Statut |\n|---|---|---|\n| GH-2 | deux | ouvert |\n")
        self.state["pulls"]["7"]["body"] = ("Registre:\n- GH-2 : close\n- ZZ-9 : closed\n"
                                            "- GH-3 : opened\n- GH-4 : unchanged\n\nSavoir: none.\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kept in another repository's backlog: ZZ-9;", r.stderr)
        self.assertIn("passation.sh --fermer", r.stderr)

    def test_public_repository_refuses_a_detail_after_the_verdict(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"]["body"] = "Registre:\n- GH-1 : closed \u2014 a private note\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("public repository (or visibility unknown): the 'Registre:' block holds ids only", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_unknown_visibility_refuses_a_detail_as_public(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "internal"
        self.state["pulls"]["7"]["body"] = "Registre:\n- GH-1 : close \u2014 remesur\u00e9 : 3 lignes\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("holds ids only", r.stderr)

    def test_unreadable_visibility_refuses_a_detail_as_public(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility_fails"] = True
        self.state["pulls"]["7"]["body"] = "Registre:\n- GH-1 : close (3 lines)\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("(or visibility unknown): the 'Registre:' block holds ids only", r.stderr)

    def test_an_id_outside_letters_digits_dot_dash_stays_unreadable(self):
        # The ids go into grep -E and an unquoted for loop after the merge: no pattern or glob character gets in.
        self.commit("dev/notes.md", "notes\n")
        for body in ("Registre:\n- GH-1* : closed\n", "Registre:\n- ZZ-9|.* : closed\n",
                     "Registre:\n- GH-1 : closed\n-\n", "Registre:\n- GH-1 : closed\n- \n"):
            with self.subTest(body=body):
                self.state["pulls"]["7"]["body"] = body
                r = self.run_pret()
                self.assertEqual(r.returncode, 1)
                self.assertIn("unreadable line", r.stderr)

    def public(self, body, claude=None, **kw):
        self.setUp()
        self.commit("dev/notes.md", "notes\n")
        if claude is not None:
            self.commit("CLAUDE.md", claude)
        self.state["visibility"] = "public"
        self.state["pulls"]["7"].update({"body": body, "title": "A change"}, **kw)
        return self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")

    def test_public_repository_refuses_a_body_without_its_form(self):
        whole = self.FORM + "Le d\u00e9tail.\n"
        cases = {"'What:'": whole.replace("What: x", "What:"), "'Why:'": whole.replace("Why: y\n", ""),
                 "'Unchanged:'": whole.replace("Unchanged:", "Kept:"), "'Risk:'": whole.replace("Risk: low", "Risk:  "),
                 "'## D\u00e9tail (fran\u00e7ais)'": whole.replace("## D\u00e9tail", "## Detail"),
                 "'What:' 'Why:' 'Unchanged:' 'Risk:'": "## D\u00e9tail (fran\u00e7ais)\n\n" + self.FORM}
        for missing, body in cases.items():
            for claude in (None, "# x\n\nLanguage case: international\n"):
                with self.subTest(missing=missing, claude=claude):
                    r = self.public(body, claude)
                    self.assertEqual(r.returncode, 1)
                    self.assertIn("the body lacks %s. It opens" % missing, r.stderr)
                    self.assertNotIn("merged", self.after)
                    self.assertFalse([c for c in self.calls() if "ready" in c or "ready_for_review" in c[-1]],
                                     "refused before the pull request is marked ready")

    def test_a_body_that_loses_its_form_during_the_checks_does_not_merge(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility"] = "public"
        self.state["pulls"]["7"].update(body=self.FORM, title="A change")
        self.state["body_when_ready"] = "Edited.\n"
        r = self.run_pret(PRET_NAMES=self.names_file(), PRET_TEST="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("its title or its body changed and no longer passes", r.stderr)
        self.assertNotIn("merged", self.after)
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_public_repository_merges_a_body_with_its_form(self):
        r = self.public((self.FORM + "Registre: aucun\n").replace("\n", "\r\n"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_french_speaking_public_repository_needs_no_form(self):
        r = self.public("Relecture: Opus\nTout en fran\u00e7ais.\n", "# x\n\nLanguage case: francophone\n")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_text_in_the_other_language_is_refused(self):
        francophone = "# x\n\nLanguage case: francophone\n"
        french = self.FORM + "Le d\u00e9tail, pour la suite.\n"
        for body, claude, title, what in (
                (french, None, "Corrige la lecture des fragments", "the title is in French"),
                (french.replace("What: x", "What: corrige la lecture des fragments dans une demande et le refus"), None, "A change", "Risk"),
                (self.FORM + "What the script does when it is run.\n", None, "A change", "is in English"),
                ("Tout.\n", francophone, "Read the fragments of the branch", "the title is in English")):
            with self.subTest(what=what):
                r = self.public(body, claude, title=title)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn(what if what != "Risk" else "the part of the body before '## D\u00e9tail (fran\u00e7ais)' is in French", r.stderr)
                self.assertNotIn("merged", self.after)
        for title, code in (("Lit les fragments de la branche", 0), ("Relance run et check apr\u00e8s fix", 0), ("Read the fragments of the branch", 1)):
            with self.subTest(private=title):
                self.setUp()
                self.commit("dev/notes.md", "notes\n")
                self.state["pulls"]["7"]["title"] = title
                self.assertEqual(self.run_pret(PRET_TEST="1").returncode, code)

    def test_a_change_of_more_than_notes_names_its_reader(self):
        def run(path, relecture, **kw):
            self.setUp()
            self.commit(path, "x\n")
            self.state["pulls"]["7"].update(body=relecture + "Constats:\n- aucun\nRegistre:\n- GH-1 : closed\n", **kw)
            return self.run_pret(PRET_TEST="1", NOT_DELIVERED="^")
        for relecture in ("Relecture: cibl\u00e9e Opus \u2014 constats : 0 / 2 / 1\n", "Relecture (contexte neuf):\n\n- sous-agent, 2 constats\n",
                          "Relecture:\nfresh context, nothing found\n",
                          "Relecture: aucun constat bloquant ; relecteur neuf Opus\n", "Relecture: None blocking, fresh reader\n"):
            with self.subTest(relecture=relecture):
                r = run("CLAUDE.md", relecture)
                self.assertEqual(r.returncode, 0, r.stderr)
        for relecture in ("", "Relecture:\n", "Relecture: auteur (Opus)\n", "Relecture: aucune, pas de sous-agent\n",
                          "Relecture: tests verts\n", "Relecture:\n- none\n", "Relecture: pas de relecture neuve\n",
                          "Relecture: par l'auteur, sans sous-agent\n", "Relecture: auto-relecture (Opus)\n", "Relecture: aucune (petit changement, Opus)\n",
                          "Relecture: none \u2014 Opus wrote it\n", "Relecture: relu par moi-m\u00eame (Opus)\n",
                          "Relecture: self-review, no subagent\n"):
            with self.subTest(relecture=relecture):
                r = run("tools/x.sh", relecture)
                self.assertEqual(r.returncode, 1)
                self.assertIn("have it reviewed in a fresh context", r.stderr)
                self.assertNotIn("merged", self.after)
        for path in ("CHANGELOG.py", "dev/README-tool.sh", "README.sh"):
            with self.subTest(path=path):
                self.assertEqual(run(path, "").returncode, 1)
        for path, kw in (("dev/AVANCEMENT.md", {}), ("dev/lots/\u00e9t\u00e9.md", {}), ("README.fr.md", {}), ("tools/x.sh", {"author": "renovate[bot]"})):
            with self.subTest(path=path, kw=kw):
                r = run(path, "", **kw)
                self.assertEqual(r.returncode, 0, r.stderr)

    # `--open`: the whole delivery in one command.
    def opening(self, title="Change", body=None, **env):
        self.state["pulls"] = {k: v for k, v in self.state["pulls"].items() if k != "7"}
        path = os.path.join(self.tmp, "body.md")
        with open(path, "w") as f:
            f.write("Relecture: cibl\u00e9e Opus\nRegistre:\n- GH-1 : closed\n" if body is None else body)
        return self.run_pret("--open", title, path, **env)

    def posts(self):
        return [c for c in self.calls() if "POST" in c]

    def test_open_writes_the_version_pushes_once_and_merges(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Two.\n")
        r = self.opening()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("opened #8: https://github.com/org/repo/pull/8", r.stderr)
        self.assertEqual(self.after["merged"]["title"], "Change (#8)")
        self.assertEqual(self.after["merged"]["sha"], git(self.work, "rev-parse", "HEAD"))
        self.assertEqual(git(self.work, "log", "-1", "--format=%s"), "Release v0.1.0")
        self.assertEqual(len([c for c in self.posts() if c[-1].endswith("/pulls") or "repos/org/repo/pulls" in c]), 1)
        self.assertFalse([c for c in self.calls() if "ready_for_review" in " ".join(c)], "opened ready: one run of the checks")

    def test_open_publishes_nothing_when_something_is_missing(self):
        def attempt(path, what, **kw):
            with self.subTest(what=what):
                self.setUp()
                self.commit(path, "two\n")
                self.state.update(kw.pop("state", {}))
                r = self.opening(PRET_NAMES=self.names_file(), PRET_TEST="1", **kw)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn(what, r.stderr)
                self.assertEqual(self.posts(), [])
                self.assertEqual(git(self.origin, "branch", "--list", "feature"), "")
        attempt("src/app.txt", "adds no fragment")
        attempt("src/app.txt", "fresh context", body="Registre:\n- GH-1 : closed\n")
        attempt("dev/notes.md", "the title is in English", title="Read the notes of the branch")
        attempt("dev/notes.md", "holds private-names entry", title="Zorblax", body=self.FORM, state={"visibility": "public"})
        attempt("dev/notes.md", "already open for branch feature", state={"pulls": {"9": {"branch": "feature", "live": False}}})
        self.setUp()
        self.commit("dev/notes.md", "two\n")
        self.write(".changes/unreleased/Fix-1.yaml", "kind: Fix\nbody: x\n")
        self.assertIn("fragment not committed: .changes/unreleased/Fix-1.yaml", self.opening().stderr)
        self.setUp()
        git(self.work, "checkout", "-q", "main")
        self.assertIn("branch of its own, not on main", self.opening().stderr)

    def test_open_takes_a_branch_already_pushed_and_a_second_try(self):
        self.commit("dev/notes.md", "two\n")
        self.state["create_fails"] = True
        r = self.opening()
        self.assertEqual(r.returncode, 1)
        self.assertIn("run the same command again", r.stderr)
        del self.state["create_fails"]
        r = self.opening()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_open_waits_for_another_ready_pull_request_before_it_pushes(self):
        self.commit("dev/notes.md", "two\n")
        self.state["pulls"]["3"] = {"branch": "other", "draft": False, "body": ""}
        r = self.opening(PRET_TIMEOUT="0")
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertEqual(self.posts(), [])

    def test_open_turns_a_pull_request_that_fails_into_a_draft(self):
        self.commit("dev/notes.md", "two\n")
        self.state["check_runs"][0]["conclusion"] = "failure"
        r = self.opening()
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertTrue(self.after["pulls"]["8"]["draft"])

    def test_open_refuses_a_wrong_call(self):
        for args in (("--open",), ("--open", "Title"), ("--open", "", os.devnull), ("--open", "Title", "/absent"), ("--open", "T", "f", "x")):
            with self.subTest(args=args):
                self.assertEqual(self.run_pret(*args).returncode, 2)

    def test_a_fragment_goes_with_a_delivered_change_only(self):
        fragment = "kind: Fix\nbody: %s\n"
        for files, what in (({"dev/notes.md": "x\n", ".changes/unreleased/Fix-1.yaml": fragment % "Text."}, "so no fragment"),
                            ({"src/app.txt": "two\n", ".changes/unreleased/Fix-1.yaml": fragment % '""'}, "has no text"),
                            ({"src/app.txt": "two\n", ".changes/unreleased/Fix-1.yaml": fragment % ""}, "has no text"),
                            ({"src/app.txt": "two\n", ".changes/unreleased/Fix-1.yaml": fragment % "|-"}, "has no text"),
                            ({"src/app.txt": "two\n", ".changes/unreleased/Fix-1.yaml": fragment % "null"}, "has no text"),
                            ({"src/app.txt": "two\n", ".changes/unreleased/Fix-1.yaml": fragment % "'' # x"}, "has no text")):
            with self.subTest(what=what):
                self.setUp()
                for path, text in files.items():
                    self.commit(path, text)
                r = self.run_pret()
                self.assertEqual(r.returncode, 1)
                self.assertIn(what, r.stderr)

    def test_an_unknown_language_case_does_not_merge(self):
        for claude in ("Language case: french\n", "Language case: francophone\nLanguage case: international\n",
                       "Language case:\n", "Language case:", "Language case: \r\n"):
            with self.subTest(claude=claude):
                r = self.public(self.FORM, claude)
                self.assertEqual(r.returncode, 1)
                self.assertIn("CLAUDE.md: 'Language case:'", r.stderr)

    def test_a_pull_request_of_a_bot_needs_no_form(self):
        r = self.public("Bumps x.\n", author="renovate[bot]")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_an_unreadable_visibility_checks_the_form_as_public(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["visibility_fails"] = True
        self.state["pulls"]["7"]["body"] = "Notes.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("the body lacks", r.stderr)

    def test_a_private_repository_needs_no_form(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Tout en fran\u00e7ais.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_private_repository_reads_the_forms_found_in_real_bodies(self):
        # Shapes taken from the squash commits of the organization's repositories (20/12/2026): a detail after an
        # em dash or in parentheses, lot ids, French and English verdicts, trailing blanks.
        self.commit("dev/AVANCEMENT.md", "| ID | Ligne | Statut |\n|---|---|---|\n| GH-2 | deux | ouvert |\n"
                    "| GH-5 | cinq | fait |\n| L12 | lot | fait |\n")
        self.state["pulls"]["7"]["body"] = (
            "Constats: aucun\nRegistre:\n"
            "- GH-2 : ouverte \u2014 reste : la mesure de la semaine\n"
            "- GH-5 : close \u2014 remesur\u00e9 : 4 lignes, 0 \u00e9cart\n"
            "- GH-6 : inchang\u00e9e (relue, dit encore vrai)\n"
            "- L12 : close   \n"
            "- GH-7 : opened\n- GH-8 : unchanged\n- GH-9 : open\n- GH-10 : updated\n"
            "Savoir: aucune trouvaille\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)
        self.assertNotIn("another repository", r.stderr)

    def test_an_unknown_verdict_stays_unreadable(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre:\n- GH-1 : en cours\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("unreadable line", r.stderr)

    def test_french_words_for_none(self):
        for word in ("aucun", "aucune", "rien", "none."):
            with self.subTest(word=word):
                self.setUp()
                self.commit("dev/notes.md", "notes\n")
                self.state["pulls"]["7"]["body"] = "Registre: %s\nSavoir: none.\n" % word
                r = self.run_pret()
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("merged", self.after)

    def test_none_with_prose_stays_refused(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre: aucun changement.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("must stand alone", r.stderr)

    def test_refuses_an_id_named_twice(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre:\n- GH-1 : closed\n- GH-1 : opened\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("named twice", r.stderr)

    def test_none_is_for_a_change_that_delivers_nothing(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = "Registre: none\nSavoir: none.\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)

    def test_none_is_refused_for_a_delivered_change(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        self.state["pulls"]["7"]["body"] = "Registre: none\n"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("'Registre: none' is for one that delivers nothing", r.stderr)

    def test_says_nothing_when_every_closed_line_is_here(self):
        self.commit("dev/AVANCEMENT-clos.md", "| ID | Ligne | Statut |\n|---|---|---|\n| GH-1 | un | fait |\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("another repository", r.stderr)

    def test_empty_body_leaves_the_default_message(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["body"] = None
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNone(self.after["merged"]["message"])
        self.assertFalse([c for c in self.calls() if any(a.startswith("commit_message=") for a in c)])

    def runs_of(self, *runs):
        """Check runs as (name, conclusion, suite, id), and workflow runs mapping suites to a workflow file."""
        self.state["check_runs"] = [{"id": i, "name": name, "status": "completed", "conclusion": c, "app": {"id": 15368},
                                     "check_suite": {"id": suite}, "started_at": OLD, "completed_at": OLD}
                                    for name, c, suite, i in runs]

    def workflows(self, **suites):
        self.state["workflow_runs"] = [{"check_suite_id": int(k[1:]), "path": v, "event": "pull_request"}
                                       for k, v in suites.items()]

    def test_a_check_failed_on_the_draft_then_passed_merges(self):
        # The sequence of a real pull request: the draft run fails `check` on purpose, the ready run passes it; a later
        # push's run is cancelled by the next one, whose `check` passes.
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("runner", "skipped", 10, 102),
                     ("check", "success", 11, 111), ("runner", "success", 11, 112),
                     ("check", "failure", 12, 121), ("check", "success", 13, 131),
                     ("blocks", "skipped", 20, 201), ("blocks", "success", 21, 211))
        self.workflows(s10="v.yml", s11="v.yml", s12="v.yml", s13="v.yml", s20="b.yml", s21="b.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)

    def test_waits_for_the_latest_run_of_a_workflow_before_its_jobs_are_listed(self):
        # The draft run failed `check` on purpose; the ready run is still running and lists `check` only once the jobs
        # it waits for end: the draft's failure must not stop the script meanwhile.
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("runner", "skipped", 10, 102), ("runner", "success", 11, 112))
        self.workflows(s10="v.yml", s11="v.yml")
        self.state["workflow_runs"][1].update(status="in_progress", complete_after=3)
        self.state["new_runs"] = [{"after": 3, "run": {"id": 113, "name": "check", "status": "completed",
                                                       "conclusion": "success", "app": {"id": 15368},
                                                       "check_suite": {"id": 11}, "completed_at": OLD}}]
        r = self.run_pret(PRET_TIMEOUT="20")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)

    def test_a_latest_run_still_running_keeps_waiting(self):
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("runner", "success", 11, 112))
        self.workflows(s10="v.yml", s11="v.yml")
        self.state["workflow_runs"][1]["status"] = "in_progress"
        r = self.run_pret()
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("checks still pending", r.stderr)

    def test_the_latest_run_of_a_workflow_decides_once_finished(self):
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "success", 10, 101), ("runner", "success", 11, 112), ("check", "failure", 11, 113))
        self.workflows(s10="v.yml", s11="v.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)

    def test_a_queued_latest_run_waits_even_with_its_check_passed(self):
        # `check` is listed and passed, but its workflow run is not over: another job may still fail.
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "success", 11, 111))
        self.workflows(s11="v.yml")
        self.state["workflow_runs"][0]["status"] = "queued"
        r = self.run_pret()
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("checks still pending", r.stderr)

    def test_a_latest_run_that_ended_without_jobs_counts_by_its_conclusion(self):
        # lint.yml failed, then ran again on the same head and was cancelled before any job: no job is listed for it.
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "success", 10, 101), ("lint", "failure", 11, 111))
        self.workflows(s10="v.yml", s11="lint.yml", s12="lint.yml")
        self.state["workflow_runs"][2]["conclusion"] = "cancelled"
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)
        self.assertIn("failed: lint.yml (cancelled)", r.stderr)

    def test_the_latest_run_failing_stops(self):
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "success", 10, 101), ("check", "failure", 11, 111))
        self.workflows(s10="v.yml", s11="v.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)
        self.assertIn("failed: check", r.stderr)

    def test_the_newest_suite_wins_over_a_later_run_of_an_older_suite(self):
        # A cancelled run's last job reports after the next run's job was created: its run id is higher.
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 300), ("check", "success", 11, 200))
        self.workflows(s10="v.yml", s11="v.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_job_rerun_in_the_same_suite_wins(self):
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("check", "success", 10, 150))
        self.workflows(s10="v.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_suite_missing_from_the_workflow_runs_is_another_check(self):
        # Fails safe: an older failure whose workflow is unknown is not replaced by a run of a known workflow.
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("check", "success", 11, 111))
        self.workflows(s11="v.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)

    def test_the_same_name_in_another_workflow_is_another_check(self):
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("check", "success", 11, 111))
        self.workflows(s10="other.yml", s11="v.yml")
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)
        self.assertIn("failed: check", r.stderr)

    def test_the_same_workflow_on_another_event_is_another_check(self):
        self.commit("dev/notes.md", "notes\n")
        self.runs_of(("check", "failure", 10, 101), ("check", "success", 11, 111))
        self.workflows(s10="v.yml", s11="v.yml")
        self.state["workflow_runs"][0]["event"] = "push"
        r = self.run_pret()
        self.assertEqual(r.returncode, 4)

    def test_another_refusal_stops_without_a_new_round(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        self.state["merge_refusals"] = 1
        self.state["merge_refusal"] = "Repository rule violations found"
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Repository rule violations", r.stderr)
        self.assertTrue(self.after["pulls"]["7"]["draft"])
        self.assertEqual(git(self.work, "log", "--format=%s", "main..HEAD").splitlines().count("Release v0.1.0"), 1)

    def test_third_round_reverts_only_what_is_not_reverted(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        self.state["merge_refusals"] = 2
        self.state["move_base"] = True
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        subjects = git(self.work, "log", "--format=%s", "main..HEAD").splitlines()
        self.assertEqual(subjects.count("Release v0.1.0"), 3)
        self.assertEqual(sum(s.startswith('Revert "Release') for s in subjects), 2)
        self.assertFalse([s for s in subjects if s.startswith('Revert "Revert')])

    def test_environment_wins_over_pret_conf(self):
        self.commit("tools/pret.conf", "PRET_REQUIRED='check missing-one'\n")
        os.makedirs(os.path.join(self.work, "tools"), exist_ok=True)
        shutil.copy(PRET, os.path.join(self.work, "tools", "pret.sh"))
        git(self.work, "add", "-A")
        git(self.work, "commit", "-qm", "tools")
        path = os.path.join(self.tmp, "state.json")
        with open(path, "w") as f:
            json.dump(self.state, f)
        base = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"], FAKE_STATE=path,
                    FAKE_ORIGIN=self.origin, FAKE_LOG=self.log, FAKE_CHANGIE_LOG=self.changie_log,
                    PRET_REPO="org/repo", PRET_WAIT="0", PRET_TIMEOUT="1", PRET_SETTLE="0", CHANGIE="changie")
        r = subprocess.run(["bash", "tools/pret.sh"], cwd=self.work, env=base, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("missing missing-one", r.stderr)
        with open(path, "w") as f:
            json.dump(self.state, f)
        r = subprocess.run(["bash", "tools/pret.sh"], cwd=self.work, env=dict(base, PRET_REQUIRED="check"),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_new_round_reverts_the_earlier_release_once(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        self.state["merge_refusals"] = 1
        self.state["move_base"] = True
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        subjects = git(self.work, "log", "--format=%s", "main..HEAD").splitlines()
        self.assertEqual(subjects.count("Release v0.1.0"), 2)
        self.assertEqual(sum(s.startswith('Revert "Release') for s in subjects), 1)
        self.assertEqual(self.after["merged"]["sha"], git(self.work, "rev-parse", "HEAD"))

    def test_updates_the_branch_with_its_base(self):
        git(self.work, "checkout", "-q", "main")
        self.commit("other.txt", "x\n")
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "checkout", "-q", "feature")
        self.commit("dev/notes.md", "notes\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.work, "other.txt")))

    def test_stops_on_a_conflict_with_the_base(self):
        git(self.work, "checkout", "-q", "main")
        self.commit("src/app.txt", "base\n")
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "checkout", "-q", "feature")
        self.commit("src/app.txt", "branch\n")
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("conflicts with main", r.stderr)
        self.assertEqual(git(self.work, "status", "--porcelain"), "")

    def test_says_when_changie_does_not_run(self):
        self.commit("src/app.txt", "two\n")
        self.commit(".changes/unreleased/Feature-1.yaml", "kind: Feature\nbody: Adds two. It is better.\n")
        r = self.run_pret(FAKE_CHANGIE_BROKEN="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not run", r.stderr)
        self.assertNotIn("no fragment", r.stderr)

    def test_refuses_uncommitted_changes(self):
        self.write("dev/notes.md", "dirty\n")
        git(self.work, "add", "dev/notes.md")
        r = self.run_pret()
        self.assertEqual(r.returncode, 1)
        self.assertIn("uncommitted", r.stderr)

    def renovate_commit(self, path, age, committer="noreply@github.com"):
        """A commit of Renovate as GitHub records it, with the release age status `age` (None: no such status)."""
        self.write(path, "two\n")
        git(self.work, "add", "-A")
        subprocess.run(["git", "commit", "-qm", "chore(deps): update", "--author",
                        "renovate[bot] <29139614+renovate[bot]@users.noreply.github.com>"], cwd=self.work, check=True,
                       env=dict(os.environ, GIT_COMMITTER_NAME="GitHub", GIT_COMMITTER_EMAIL=committer))
        self.state["pulls"]["7"]["author"] = "renovate[bot]"
        if age:
            self.state.setdefault("status_at", {})[git(self.work, "rev-parse", "HEAD")] = {
                "total_count": 1, "state": age, "statuses": [{"context": "renovate/stability-days", "state": age}]}

    def renovate_then_session(self, age, **kw):
        self.renovate_commit("src/app.txt", age, **kw)
        self.commit(".changes/unreleased/Fix-1.yaml", "kind: Fix\nbody: Updates a dependency. No change of our own.\n")

    def held_back(self, why):
        head = git(self.work, "rev-parse", "HEAD")
        pushed = git(self.work, "ls-remote", "origin")
        r = self.run_pret()
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn(why, r.stderr)
        self.assertNotIn("merged", self.after)
        self.assertEqual(git(self.work, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.work, "ls-remote", "origin"), pushed)
        self.assertTrue(self.after["pulls"]["7"]["draft"])

    def test_keeps_the_release_age_when_a_commit_was_added_to_a_renovate_branch(self):
        self.renovate_then_session("pending")
        self.held_back("release age not met")

    def test_keeps_the_release_age_of_every_commit_of_renovate(self):
        self.renovate_commit("src/other.txt", "pending")
        self.renovate_then_session("success")
        self.held_back("release age not met")

    def test_does_not_trust_a_rewritten_commit_of_renovate(self):
        self.renovate_then_session(None, committer="someone@example.invalid")
        self.held_back("was rewritten")

    def test_merges_a_renovate_branch_once_its_release_age_is_met(self):
        self.renovate_then_session("success")
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("merged", self.after)

    def test_merges_a_renovate_branch_that_carries_no_release_age(self):
        self.renovate_then_session(None)
        r = self.run_pret()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_says_when_the_clone_is_behind_a_renovate_pull_request(self):
        self.renovate_then_session("success")
        git(self.work, "push", "-q", "origin", "feature")
        git(self.work, "reset", "-q", "--hard", "HEAD~1")
        r = self.run_pret()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("is behind the pull request", r.stderr)
        self.assertNotIn("merged", self.after)

    def test_reads_the_head_of_a_renovate_pull_request_without_a_commit_of_renovate(self):
        self.commit("dev/notes.md", "notes\n")
        self.state["pulls"]["7"]["author"] = "renovate[bot]"
        self.state["status_at"] = {git(self.work, "rev-parse", "HEAD"): {"total_count": 1, "state": "pending", "statuses": [
            {"context": "renovate/stability-days", "state": "pending"}]}}
        r = self.run_pret()
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertNotIn("merged", self.after)


if __name__ == "__main__":
    unittest.main()
