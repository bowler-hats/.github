"""Tests of the third check of the `garde` plugin's hook: no private name published to a public repository of the
organization (a push, a gh command, a GitHub MCP tool call), with the list read from private-names.txt of a sibling
clone. Every name here is fictitious. Run: python3 -m unittest discover -s garde/tests -v
"""

import os
import subprocess
import sys
import time
import unittest

from test_plugin import HERE, Hook, change, clone, git, write  # noqa: F401

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hooks"))
import garde_hook  # noqa: E402

LIST = "# fictitious private names\nZorblax\n\n  =QUUX  \nacme-secret-repo\nbowler-hats/common\n"
TARGET = "bowler-hats/example"


class Matching(unittest.TestCase):
    """The shared vectors: the same verdicts in the hook, in pret.sh and in the organization's check."""

    VECTORS = (("hello Zorblax", 1), ("ZORBLAX!", 1), ("Zorblaxes", None), ("my_Zorblax", None), ("quux", None),
               ("QUUX.", 2), ("see acme-secret-repo/x", 3), ("acme-secret-repo2", None), ("the common case", None),
               ("https://github.com/bowler-hats/common/pull/1", 4),
               ("zorblax.", 1), ("\u00e9Zorblax", None), ("Quux", None), ("(QUUX)", 2),
               ("Spaced", 5), ("spaced", None), ("STRASSE", 6), ("strasse", 6), ("Stra\u00dfen", None))

    def test_shared_vectors(self):
        """The same list and verdicts as test_shared_vectors of kit/tests/test_pret.py: `= X` drops the spaces after
        `=`, an empty `=` is no entry, and case folding is Unicode's (`ß` and `ss` alike), as in jq/Oniguruma."""
        names = garde_hook.Names()
        names.add(LIST + "= Spaced\nStra\u00dfe\n=\n")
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

    def test_script_that_cannot_be_read_beside_gh(self):
        """GH-175: a `gh` that only reads does not make an unread script a publication; a script the line itself
        writes, feeds or hands a `gh` still is one."""
        script = os.path.join(self.tmp, "made.sh")
        read, post = "gh api repos/bowler-hats/example --jq .id", "gh pr comment 1 --body x"
        for command in ("bash %s; %s" % (script, read), "%s; bash %s" % (read, script),
                        "bash %s && %s 2>/dev/null" % (script, read)):
            with self.subTest(command=command):
                self.assertIsNone(self.call([], command))
        for command in ("bash %s %s" % (script, post), "printf '%s' | bash" % post,
                        "cat > %s <<'EOF'\n%s\nEOF\nbash %s" % (script, post, script),
                        "echo '%s' > %s; bash %s" % (post, script, script),
                        "echo '%s' > %s; X=$(bash %s)" % (post, script, script),
                        "%s > %s; bash %s" % (read, script, script), "%s | bash" % read,
                        "%s | tee %s; bash %s" % (read, script, script), "{ %s; } > %s; bash %s" % (read, script, script),
                        "( %s ) > %s; bash %s" % (read, script, script), "exec > %s; %s; bash %s" % (script, read, script),
                        "%s | cat > %s; bash %s" % (read, script, script), "%s | (bash)" % read, "bash <(%s)" % read,
                        "gh alias set post 'pr comment 1 --body x'; bash %s" % script,
                        "gh release download v1 -p '*' -O %s; bash %s" % (script, script),
                        "%s 1<>%s; bash %s" % (read, script, script),
                        "bash -c '%s; bash %s' > %s" % (read, script, script)):
            with self.subTest(command=command):
                self.assertIn("cannot read the text", self.call([], command) or "")
        self.denied(self.call([], "bash %s; gh pr comment 3 --body Zorblax" % script), 1)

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

    # ------------------------------------------------------------ the review's points

    def test_list_fetched_when_no_clone_has_it_yet(self):
        late_srv = os.path.join(self.tmp, "srv", "bowler-hats", "late.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", late_srv], check=True)
        subprocess.run(["rm", "-rf", self.lists], check=True)
        late = os.path.join(self.tmp, "late")                         # cloned before the list existed
        subprocess.run(["git", "clone", "-q", late_srv, late], check=True, capture_output=True)
        seed = os.path.join(self.tmp, "elsewhere", "seed")
        subprocess.run(["git", "clone", "-q", late_srv, seed], check=True, capture_output=True)
        self.set_list(LIST, clone=seed)
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "Port the fix from Zorblax")
        self.denied(self.call([], "git push origin work"), 1)

    def test_only_the_gh_command_is_read(self):
        folder = os.path.join(self.tmp, "Zorblax-work")
        os.makedirs(folder)
        self.assertIsNone(self.call([], "cd %s && gh pr comment 3 -R bowler-hats/example --body ok" % folder))
        self.assertIsNone(self.call([], "echo Zorblax; gh pr comment 3 --body ok"))

    def test_gh_repo_and_glued_repo_flag(self):
        other = clone(self.tmp, "other", "someone", "else")
        for command in ("GH_REPO=bowler-hats/example gh pr comment 3 --body Zorblax",
                        "export GH_REPO=bowler-hats/example; gh pr comment 3 --body Zorblax",
                        "env GH_REPO=bowler-hats/example gh issue comment 3 -b Zorblax",
                        "gh pr comment 3 -Rbowler-hats/example --body Zorblax",
                        "gh pr comment 3 -R bowler-hats/example -bZorblax"):
            with self.subTest(command=command):
                self.denied(self.call([], command, cwd=other), 1)
        self.assertIsNone(self.call([], "gh pr comment 3 --body Zorblax", cwd=other))
        os.environ["GH_REPO"] = "bowler-hats/example"
        self.addCleanup(os.environ.pop, "GH_REPO", None)
        self.denied(self.call([], "gh pr comment 3 --body Zorblax", cwd=other), 1)

    def test_follow_tags(self):
        change(self.repo, {"README.md": "y\n"})
        git(self.repo, "tag", "-a", "v1-zorblax", "-m", "release")
        self.assertIn("a pushed tag name", self.denied(self.call([], "git push --follow-tags origin work"), 1))
        self.assertIn("a pushed tag name", self.denied(
            self.call([], "git -c push.followTags=true push origin work"), 1))
        self.assertIsNone(self.call([], "git push origin work"))      # a tag that is not pushed

    def test_target_unknown_is_public(self):
        other = clone(self.tmp, "other", "someone", "else")
        for command in ("gh api graphql -f query='mutation { addComment(input: {body: \"Zorblax\"}) { clientMutationId } }'",
                        "gh api -X POST repositories/123/issues/3/comments -f body=Zorblax"):
            with self.subTest(command=command):
                self.assertIn("could not be read", self.denied(self.call([], command, cwd=other), 1))
        self.assertIsNone(self.call([], "gh api graphql -f query='query { viewer { login } }'", cwd=other))

    def test_deletion_is_not_refused(self):
        self.assertIsNone(self.call([], "git push origin :fix-zorblax"))

    def test_mcp_reads_and_repository_creation(self):
        for tool in ("mcp__github__pull_request_read", "mcp__github__issue_read", "mcp__github__get_file_contents",
                     "mcp__github__list_pull_request_review_comments"):
            with self.subTest(tool=tool):
                self.assertIsNone(self.call([], tool=tool, tool_input={"owner": "bowler-hats", "repo": "example",
                                                                       "query": "Zorblax"}))
        self.denied(self.call([], tool="mcp__github__issue_write", tool_input={
            "owner": "bowler-hats", "repo": "example", "body": "Zorblax"}), 1)
        start = len(self.api.requests)
        create = {"organization": "bowler-hats", "name": "new-thing", "description": "for Zorblax"}
        self.denied(self.call([], tool="mcp__github__create_repository", tool_input=create), 1)
        self.denied(self.call([], tool="mcp__github__create_repository", tool_input=dict(create, private=False)), 1)
        self.assertIsNone(self.call([], tool="mcp__github__create_repository", tool_input=dict(create, private=True)))
        self.assertEqual(len(self.api.requests), start, "a repository being created is public unless private: true")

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
