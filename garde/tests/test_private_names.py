"""Tests of the third check of the `garde` plugin's hook: no private name published to a public repository of the
organization (a push, a gh command, a GitHub MCP tool call), with the list read from private-names.txt of a sibling
clone. Every name here is fictitious. Run: python3 -m unittest discover -s garde/tests -v
"""

import os
import subprocess
import sys
import time
import unittest

from test_plugin import HERE, Hook, change, git, write  # noqa: F401

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hooks"))
import garde_hook  # noqa: E402

LIST = "# fictitious private names\nZorblax\n\n  =QUUX  \nacme-secret-repo\nbowler-hats/common\n"
TARGET = "bowler-hats/example"


class Matching(unittest.TestCase):
    """The shared vectors: the same verdicts in the hook, in pret.sh and in the organization's check."""

    VECTORS = (("hello Zorblax", 1), ("ZORBLAX!", 1), ("Zorblaxes", None), ("my_Zorblax", None), ("quux", None),
               ("QUUX.", 2), ("see acme-secret-repo/x", 3), ("acme-secret-repo2", None), ("the common case", None),
               ("https://github.com/bowler-hats/common/pull/1", 4),
               ("zorblax.", 1), ("\u00e9Zorblax", None), ("Quux", None), ("(QUUX)", 2))

    def test_shared_vectors(self):
        names = garde_hook.Names()
        names.add(LIST)
        for text, entry in self.VECTORS:
            with self.subTest(text=text):
                self.assertEqual(names.find(text), None if entry is None else "entry %d of private-names.txt" % entry)


class Names(Hook):
    def setUp(self):
        super().setUp()
        self.api.visibility[TARGET] = "public"
        self.list_srv = os.path.join(self.tmp, "srv", "bowler-hats", "names.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.list_srv], check=True)
        self.lists = os.path.join(self.tmp, "names")
        os.makedirs(self.lists)
        git(self.lists, "init", "-q", "-b", "main")
        git(self.lists, "remote", "add", "origin", self.list_srv)
        self.set_list(LIST)
        git(self.lists, "fetch", "-q", "origin")

    def set_list(self, text, clone=None):
        d = clone or self.lists
        write(d, {"private-names.txt": text})
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", "list")
        git(d, "push", "-q", "origin", "HEAD:main")

    def denied(self, why, entry):
        self.assertIsNotNone(why)
        self.assertIn("entry %d of private-names.txt" % entry, why)
        for name in ("zorblax", "quux", "acme-secret-repo", "bowler-hats/common"):
            self.assertNotIn(name, why.lower())
        return why

    # ------------------------------------------------------------ pushes

    def test_commit_message(self):
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Port the fix from Zorblax")
        why = self.denied(self.call([], "git push -u origin work"), 1)
        self.assertIn("the message of commit", why)
        self.assertIn(TARGET, why)

    def test_added_line_and_path(self):
        change(self.repo, {"docs/a.md": "see acme-secret-repo/x for details\n"})
        self.assertIn("an added line in docs/a.md", self.denied(self.call([], "git push origin work"), 3))
        git(self.repo, "reset", "-q", "--hard", "HEAD~1")
        change(self.repo, {"notes/QUUX.md": "nothing\n"})
        self.assertIn("a path added", self.denied(self.call([], "git push origin work"), 2))

    def test_removed_line_and_case_rules_pass(self):
        change(self.repo, {"docs/a.md": "Zorblaxes and quux and my_Zorblax\n"})
        self.assertIsNone(self.call([], "git push origin work"))

    def test_branch_and_tag_names(self):
        git(self.repo, "checkout", "-q", "-b", "fix-zorblax")
        self.assertIn("a pushed branch name", self.denied(self.call([], "git push origin fix-zorblax"), 1))
        git(self.repo, "checkout", "-q", "work")
        self.assertIn("a pushed branch name", self.denied(self.call([], "git push origin work:QUUX"), 2))
        git(self.repo, "tag", "acme-secret-repo-1")
        self.assertIn("a pushed tag name", self.denied(self.call([], "git push origin acme-secret-repo-1"), 3))

    def test_private_target_untouched(self):
        self.api.visibility[TARGET] = "private"
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Port the fix from Zorblax")
        self.assertIsNone(self.call([], "git push origin work"))
        del self.api.visibility[TARGET]                              # 404: not visible, private
        self.assertIsNone(self.call([], "gh pr comment 3 --body 'Zorblax'"))

    def test_unknown_visibility_is_public(self):
        self.api.visibility[TARGET] = 403
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Port the fix from Zorblax")
        self.assertIn("could not be read", self.denied(self.call([], "git push origin work"), 1))

    def test_public_target_without_list(self):
        subprocess.run(["rm", "-rf", self.lists], check=True)
        change(self.repo, {"README.md": "y\n"})
        why = self.call([], "git push origin work")
        self.assertIn("clone the organization's repository that holds private-names.txt", why)
        self.assertIn("no private-names.txt was found", self.call([], "gh pr comment 3 --body hi"))

    def test_list_read_from_the_server_not_the_working_tree(self):
        write(self.lists, {"private-names.txt": "Frobnitz\n"})          # uncommitted: not read
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "about Frobnitz")
        self.assertIsNone(self.call([], "git push origin work"))
        other = os.path.join(self.tmp, "elsewhere", "other")
        subprocess.run(["git", "clone", "-q", self.list_srv, other], check=True)
        self.set_list(LIST + "Frobnitz\n", clone=other)                # pushed by someone else: fetched
        self.denied(self.call([], "git push origin work"), 5)

    def test_fetch_failure_reads_last_fetched(self):
        os.rename(self.list_srv, self.list_srv + ".gone")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Port the fix from Zorblax")
        self.assertIn("could not be fetched: read as last fetched", self.denied(self.call([], "git push"), 1))

    # ------------------------------------------------------------ gh commands

    def test_gh_commands(self):
        files = {"body.md": "Thanks to QUUX.\n"}
        write(self.tmp, files)
        body = os.path.join(self.tmp, "body.md")
        for command, entry in (
                ("gh pr comment 3 --body 'from Zorblax'", 1),
                ("gh issue create --title 'QUUX' --body x", 2),
                ("gh pr create --title t --body-file %s --head work" % body, 2),
                ("gh pr review 3 --approve -F %s" % body, 2),
                ("gh api -X PATCH repos/bowler-hats/example/pulls/3 -f body='see acme-secret-repo'", 3),
                ("gh api repos/bowler-hats/example/issues/3/comments -F body=@%s" % body, 2),
                ("gh pr comment 3 --body-file - <<'EOF'\nlinks: https://github.com/bowler-hats/common/pull/1\nEOF", 4),
                ('gh pr edit 3 --body "$(cat <<\'EOF\'\nZorblax\nEOF\n)"', 1),
                ('gh pr edit 3 --body "$(cat %s)"' % body, 2),
                ("gh api repos/bowler-hats/example/issues --input - <<< '{\"title\": \"Zorblax\"}'", 1),
                ("gh -R bowler-hats/example release create v1 -n 'QUUX notes'", 2),
                ("timeout 30 bash -c \"gh issue comment 4 -b 'zorblax.'\"", 1)):
            with self.subTest(command=command):
                self.denied(self.call([], command), entry)

    def test_gh_commands_that_pass(self):
        for command in ("gh pr view 3", "gh api repos/bowler-hats/example/pulls/3",
                        "gh api -X GET repos/bowler-hats/example/issues -f state=Zorblax",
                        "gh pr comment 3 --body 'Zorblaxes are fine'", "gh issue list --search Zorblax",
                        "gh pr comment 3 -R someone/else --body Zorblax"):
            with self.subTest(command=command):
                self.assertIsNone(self.call([], command))

    def test_gh_text_that_cannot_be_read(self):
        for command in ("echo hi | gh pr comment 3 -F -", "gh pr comment 3 --body-file /nowhere/b.md",
                        "gh api repos/bowler-hats/example/issues --input /nowhere/x.json"):
            with self.subTest(command=command):
                self.assertIn("cannot read the text", self.call([], command))

    # ------------------------------------------------------------ GitHub MCP tools

    def test_mcp_tool(self):
        why = self.call([], tool="mcp__github__add_issue_comment",
                        tool_input={"owner": "bowler-hats", "repo": "example", "issue_number": 3, "body": "QUUX."})
        self.assertIn("the tool input field body", self.denied(why, 2))
        why = self.call([], tool="mcp__github__create_or_update_file", tool_input={
            "owner": "bowler-hats", "repo": "example", "path": "a.md", "content": "x", "message": "m",
            "files": [{"content": "Zorblax"}]})
        self.assertIn("files[0].content", self.denied(why, 1))
        self.assertIsNone(self.call([], tool="mcp__github__search_issues",
                                    tool_input={"owner": "bowler-hats", "repo": "example", "query": "Zorblax"}))
        self.assertIsNone(self.call([], tool="mcp__github__add_issue_comment",
                                    tool_input={"owner": "someone", "repo": "else", "body": "Zorblax"}))
        self.api.visibility[TARGET] = "private"
        self.assertIsNone(self.call([], tool="mcp__github__add_issue_comment",
                                    tool_input={"owner": "bowler-hats", "repo": "example", "body": "Zorblax"}))

    # ------------------------------------------------------------ fast path

    def test_messages(self):
        """The reasons, printed with -v (they name the entry and the place, never the name)."""
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Port the fix from Zorblax")
        for why in (self.call([], "git push origin work"), self.call([], "echo hi | gh pr comment 3 -F -")):
            self.assertTrue(why.startswith("garde: "))
            if "-v" in sys.argv:
                print("\n" + why)
        subprocess.run(["rm", "-rf", self.lists], check=True)
        why = self.call([], "git push origin work")
        if "-v" in sys.argv:
            print("\n" + why)

    def test_fast_path(self):
        start = len(self.api.requests)
        for command in ("ls -la", "echo Zorblax", "git status", "grep -rn gh .", "cat body.md | wc -l"):
            with self.subTest(command=command):
                t = time.monotonic()
                self.assertIsNone(self.call([], command))
                self.assertLess(time.monotonic() - t, 5)
        self.assertEqual(len(self.api.requests), start, "a command that publishes nothing reads no visibility")

    def test_visibility_read_once_per_run(self):
        start = len(self.api.requests)
        self.assertIsNone(self.call([], "gh pr comment 3 --body a; gh pr comment 4 --body b"))
        self.assertEqual(len(self.api.requests) - start, 1)


if __name__ == "__main__":
    unittest.main()
