"""Tests of the `garde` plugin (garde/hooks): its hooks file, the guard before a push and the refusal of an unsigned
Owner-approval line.

Run: python3 -m unittest discover -s garde/tests -v   (PyYAML needed for the push tests, which run garde.py).
"""

import glob
import http.server
import json
import random
import re
import string
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PLUGIN = os.path.join(ROOT, "garde")
HOOK = os.path.join(PLUGIN, "hooks", "garde_hook.py")
sys.path.insert(0, os.path.join(PLUGIN, "hooks"))
import garde_hook  # noqa: E402

SHA = "a" * 40
APPROVE = "gh api -X POST repos/bowler-hats/example/issues/12/comments -f body='Owner-approval: %s'" % SHA


def git(d, *args):
    subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false"] + list(args), check=True, capture_output=True)


def clone(tmp, name="target", owner="bowler-hats", repo="example"):
    """A clone of a bare repository served from <tmp>/srv/<owner>/<repo>.git (its default branch `main` is the base),
    with a branch `work` checked out."""
    srv = os.path.join(tmp, "srv", owner, repo + ".git")
    os.makedirs(srv)
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", srv], check=True)
    d = os.path.join(tmp, name)
    os.makedirs(d)
    git(d, "init", "-q", "-b", "main")
    git(d, "remote", "add", "origin", srv)
    write(d, {"README.md": "x\n", "renovate.json": '{"extends": ["config:recommended"], "minimumReleaseAge": "3 days"}\n'})
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "base")
    git(d, "push", "-q", "origin", "main")
    git(d, "fetch", "-q", "origin")
    git(d, "checkout", "-q", "-b", "work")
    return d


def git_out(d, *args):
    return subprocess.run(["git", "-C", d] + list(args), check=True, capture_output=True, text=True).stdout.strip()


def write(d, files):
    for p, t in files.items():
        full = os.path.join(d, p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(t)


def change(d, files):
    write(d, files)
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "change")


class FakeApi(http.server.ThreadingHTTPServer):
    """GitHub's API as the hook reads it (GET /repos/<owner>/<name>), served locally: `visibility` maps owner/name to
    "public", "private", or an HTTP status for any other answer; a repository it does not name is private (404)."""

    def __init__(self):
        self.visibility, self.requests = {}, []
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                api.requests.append(self.path)
                repo = self.path.split("/repos/", 1)[-1]
                v = api.visibility.get(repo, 404)
                if isinstance(v, int):
                    self.send_response(v)
                    self.end_headers()
                    return
                body = json.dumps({"full_name": repo, "visibility": v, "private": v != "public"}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        super().__init__(("127.0.0.1", 0), Handler)


class Hook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(subprocess.run, ["rm", "-rf", self.tmp])
        self.repo = clone(self.tmp)
        self.api = FakeApi()
        threading.Thread(target=self.api.serve_forever, daemon=True).start()
        self.addCleanup(self.api.server_close)
        self.addCleanup(self.api.shutdown)
        env = mock.patch.dict(os.environ, {"GARDE_REPO_ID": "7", "GARDE_GITHUB_API": "http://127.0.0.1:%d" %
                                           self.api.server_address[1], "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        env.start()
        self.addCleanup(env.stop)
        # The hook counts its nine minutes from its own start, a new process each time; here the module is loaded once
        # for the whole suite, which can last longer.
        clock = mock.patch.object(garde_hook, "DEADLINE", time.monotonic() + 540)
        clock.start()
        self.addCleanup(clock.stop)

    def transcript(self, items):
        folder = os.path.join(self.tmp, "projects", "p")              # as Claude Code keeps them
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "t%d.jsonl" % len(os.listdir(folder)))
        with open(path, "w", encoding="utf-8") as f:
            for e in items:
                f.write(json.dumps(e) + "\n")
        return path

    def call(self, items, command=None, tool="Bash", tool_input=None, cwd=None):
        """Runs the hook as Claude Code does (JSON on stdin); returns the denial reason or None."""
        ev = {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": cwd or self.repo,
              "tool_input": tool_input if tool_input is not None else {"command": command},
              "transcript_path": self.transcript(items)}
        r = subprocess.run([sys.executable, HOOK], input=json.dumps(ev), capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr)
        if not r.stdout.strip():
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]


class Approval(Hook):
    """A line `Owner-approval: <sha>` without the owner's signature is refused; a signed line passes (the lock checks
    the signature); mentions without the line pass."""

    SIGNED = "Owner-approval: %s gA1.YXV0aA.Y2xpZW50.c2ln.aWQ" % SHA

    def test_unsigned_line_refused(self):
        for command in (APPROVE, "gh pr comment 12 --body 'Owner-approval: %s'" % SHA,
                        "curl -X POST -d '{\"body\": \"Owner-approval: %s\"}' https://api.github.com/x" % SHA,
                        "gh pr comment 12 -F - <<'EOF'\nok\nOwner-approval: %s\nEOF" % SHA,
                        "echo 'Owner-approval:%s' > b.txt" % SHA.upper()):
            with self.subTest(command=command):
                self.assertIn("without the owner's signature", self.call([], command))

    def test_signed_line_passes(self):
        self.assertIsNone(self.call([], "gh pr comment 12 --body '%s'" % self.SIGNED))
        self.assertIsNone(self.call([], "gh pr comment 12 -F - <<'EOF'\n%s\nEOF" % self.SIGNED))

    def test_mentions_pass(self):
        for command in ("grep -rn Owner-approval garde/", "git commit -m 'Owner-approval lines are signed'",
                        "echo 'Owner-approval: <head sha>'", "git log -1 %s" % SHA):
            with self.subTest(command=command):
                self.assertIsNone(self.call([], command))

    def test_github_mcp_tool(self):
        self.assertIn("without the owner's signature", self.call(
            [], tool="mcp__github__add_issue_comment",
            tool_input={"owner": "bowler-hats", "repo": "example", "issue_number": 12,
                        "body": "Owner-approval: %s" % SHA}))
        self.assertIsNone(self.call([], tool="mcp__github__add_issue_comment", tool_input={
            "owner": "bowler-hats", "repo": "example", "issue_number": 12, "body": self.SIGNED}))

    def test_file_tools_are_not_read(self):
        self.assertIsNone(self.call([], tool="Write", tool_input={"file_path": "/tmp/x", "content": APPROVE}))


class Push(Hook):
    def test_clean_push(self):
        change(self.repo, {"README.md": "y\n"})
        self.assertIsNone(self.call([], "git push -u origin work"))

    def test_analysis_timeout_refuses(self):
        """GH-57: an analysis that runs out of time refuses the push with its reason, never lets it through."""
        change(self.repo, {"README.md": "y\n"})
        real = subprocess.run

        def slow(cmd, *args, **kwargs):
            if any(str(c).endswith("garde.py") for c in cmd):
                raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))
            return real(cmd, *args, **kwargs)

        [p] = garde_hook.pushes("git push -u origin work", self.repo)
        with mock.patch.object(garde_hook.subprocess, "run", slow):
            why = garde_hook.guard_before_push(p)
        self.assertIn("did not finish", why)
        self.assertIn("never a pass", why)

    def test_clone_check_timeout_refuses(self):
        """A timeout while telling whether the folder is a clone refuses the push, never reads as "not a clone"."""
        change(self.repo, {"README.md": "y\n"})
        real = subprocess.run

        def slow(cmd, *args, **kwargs):
            if "--git-dir" in cmd:
                raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))
            return real(cmd, *args, **kwargs)

        [p] = garde_hook.pushes("git push -u origin work", self.repo)
        with mock.patch.object(garde_hook.subprocess, "run", slow):
            self.assertIn("is a clone", garde_hook.guard_before_push(p))

    def test_blocked_push(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"], "minimumReleaseAge": "1 day"}\n'})
        why = self.call([], "git push -u origin work")
        self.assertIn("G7", why)
        self.assertIn("bowler-hats/example", why)

    def test_forms_of_a_push(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        for command in ("cd %s && git push" % self.repo, "git -C %s push origin work" % self.repo,
                        "GIT_TRACE=0 git -c push.negotiate=true push -u origin HEAD:work",
                        "bash tools/pret.sh", "tools/pret.sh 12", "git status; git push"):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command, cwd=self.repo))

    def test_shell_keywords_wrappers_and_scripts(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        write(self.tmp, {"s.sh": "#!/bin/sh\ngit push origin work\n"})
        script = os.path.join(self.tmp, "s.sh")
        os.chmod(script, 0o755)
        for command in ("if true; then git push origin work; fi", "for x in a; do git push; done", "! git push",
                        "case x in x) git push;; esac", "bash -ec 'git push origin work'", "sh -lc 'git push'",
                        "watch -n 999 'git push'", "script -qc 'git push' /dev/null", "env -S 'git push'",
                        "git -c alias.sync=push sync", "/usr/lib/git-core/git-push origin work",
                        "echo git push | bash", "python3 -c \"import os; os.system('git push')\"",
                        "git rebase -x 'git push origin work' main", "bash %s" % script, script,
                        "bash <<'EOF'\ngit push origin work\nEOF", "git push 'unbalanced", "make push",
                        'git push origin "$UNSET_BRANCH"', "git push origin $(git branch --show-current)",
                        "xargs git push origin", "git push origin refs/tags/t1:refs/heads/x"):
            with self.subTest(command=command):
                if "refs/tags/t1" in command:
                    git(self.repo, "tag", "-f", "t1")
                self.assertIn("G7", self.call([], command, cwd=self.repo))

    def test_forms_that_move_the_repository(self):
        for command in ("git --git-dir=%s/.git push" % self.repo, "git --work-tree . push",
                        "GIT_DIR=%s/.git git push" % self.repo, "export GIT_DIR=x; git push",
                        "git submodule foreach git push", "git send-pack origin work",
                        "git push --recurse-submodules=on-demand"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.call([], command, cwd=self.repo))

    def test_folder_stack(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        self.assertIn("G7", self.call([], "pushd /tmp; popd; git push", cwd=self.repo))
        self.assertIn("G7", self.call([], "cd /tmp; cd -; git push", cwd=self.repo))
        self.assertIn("cannot tell the folder", self.call([], "popd; git push", cwd=self.repo))

    def test_remote_actually_named(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        org_url = git_out(self.repo, "remote", "get-url", "origin")
        other = os.path.join(self.tmp, "other")                     # a clone of the same history, origin elsewhere
        subprocess.run(["git", "clone", "-q", org_url, other], check=True)
        srv = os.path.join(self.tmp, "srv", "someone", "else.git")
        subprocess.run(["git", "clone", "-q", "--bare", org_url, srv], check=True)
        git(other, "remote", "rename", "origin", "up")
        git(other, "remote", "add", "origin", srv)
        git(other, "checkout", "-q", "-b", "work")
        change(other, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        self.assertIn("G7", self.call([], "git push up work", cwd=other))
        self.assertIn("G7", self.call([], "git -c remote.origin.pushurl=%s push origin work" % org_url, cwd=other))
        self.assertIn("changes the remotes", self.call([], "git remote rename origin gh; git push gh work",
                                                        cwd=self.repo))
        git(other, "config", "remote.pushDefault", "up")
        self.assertIn("G7", self.call([], "git push", cwd=other))

    def test_remote_or_configuration_changed_on_the_line(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        url = git_out(self.repo, "remote", "get-url", "origin")
        for command in ("git remote add up %s; git push up work" % url,
                        "git config remote.origin.pushurl %s; git push" % url,
                        "git remote set-url --push origin %s && git push" % url,
                        "HOME=/tmp git push", "XDG_CONFIG_HOME=/tmp git push", "git config alias.sync push && git sync"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.call([], command))

    def test_remote_changed_out_of_sight_before_a_push(self):
        # GH-52: the remote moves to the organization in a nested command, through .git/config or through an alias,
        # then the push of the same line would be read against the old remote: refused.
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        url = git_out(self.repo, "remote", "get-url", "origin")
        srv = os.path.join(self.tmp, "srv", "someone", "else.git")
        subprocess.run(["git", "clone", "-q", "--bare", url, srv], check=True)
        git(self.repo, "remote", "set-url", "origin", srv)
        self.assertIsNone(self.call([], "git push origin work"))           # out of the organization: allowed
        script = os.path.join(self.tmp, "move.sh")
        with open(script, "w") as f:
            f.write("git remote set-url origin %s\n" % url)
        for command in ("bash -c 'git remote set-url origin %s' && git push origin work" % url,
                        "sh -c \"git config remote.origin.url %s\"; git push origin work" % url,
                        "bash %s && git push origin work" % script,
                        "echo $(git remote set-url origin %s) && git push origin work" % url,
                        "sed -i 's#%s#%s#' .git/config && git push origin work" % (srv, url),
                        "cd .git && perl -pi -e 's#%s#%s#' config && cd .. && git push origin work" % (srv, url),
                        "git -c alias.r='remote set-url origin %s' r && git push origin work" % url,
                        "git -c alias.r='remote set-url origin %s' -c alias.s=r s && git push origin work" % url,
                        "git -c alias.r='!git remote set-url origin %s' r && git push origin work" % url,
                        "git -c alias.r='\"remote\" set-url origin %s' r && git push origin work" % url,
                        "git -c alias.r='-p remote set-url origin %s' r && git push origin work" % url,
                        "echo '[remote \"up\"]' >> .git/config && git push origin work",
                        "cat %s > .git/config && git push origin work" % script,
                        "sed -i s/a/b/ ~/.config/git/config && git push origin work",
                        "G=git; $G remote -v set-url origin %s; git push origin work" % url,
                        "git remote -v set-url origin %s; git push origin work" % url,
                        "git config --unset remote.origin.pushurl && git push origin work",
                        "git config remote.origin.pushurl %s get && git push origin work" % url,
                        "git -c alias.r='-c a.b=c remote set-url origin %s' r && git push origin work" % url,
                        "gh repo create bowler-hats/new --private --source . --remote up && git push origin work",
                        "git remote set-url origin %s && tools/pret.sh" % url):
            with self.subTest(command=command):
                self.assertIn("changes the remotes", self.call([], command) or "")
        for command in ("cat .git/config && git push origin work", "git remote -v && git push origin work",
                        "bash -c 'git remote get-url origin' && git push origin work",
                        "G=git; $G remote get-url --push origin; git push origin work",
                        "git -c alias.u='remote get-url origin' u && git push origin work",
                        'echo "$(git config --get remote.origin.url)" && git push origin work',
                        "bash -c 'git config --get user.email' && git push origin work",
                        "cd .git/hooks && chmod +x pre-commit && cd ../.. && git push origin work",
                        "node tools/gitconfig-check.mjs && git push origin work"):
            with self.subTest(command=command):                     # reading the remotes changes nothing
                self.assertIsNone(self.call([], command))

    def test_gh_repo_create_push(self):
        # GH-52: gh pushes the clone to the repository it creates, which the guard never reads.
        change(self.repo, {"README.md": "y\n"})
        for command in ("gh repo create bowler-hats/new --private --source . --push",
                        "gh repo create --source=. --public --push=true",
                        "gh repo new bowler-hats/new --private --source . --push"):
            with self.subTest(command=command):
                self.assertIn("gh repo create --push", self.call([], command) or "")
        self.assertIsNone(self.call([], "gh repo create bowler-hats/new --private --source ."))

    def test_other_branches_than_head(self):
        git(self.repo, "checkout", "-q", "-b", "other")
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        git(self.repo, "push", "-q", "origin", "other")                 # the remote has it: matching sends it
        git(self.repo, "checkout", "-q", "work")
        change(self.repo, {"README.md": "y\n"})
        for command in ("git push origin :", "git -c push.default=matching push",
                        "git -c remote.origin.mirror=true push"):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command))
        self.assertIsNotNone(self.call([], "git subtree push --prefix=sub origin x"))

    def test_unread_push_to_another_remote(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        url = git_out(self.repo, "remote", "get-url", "origin")
        git(self.repo, "remote", "rename", "origin", "up")
        srv = os.path.join(self.tmp, "srv", "someone", "else.git")
        subprocess.run(["git", "clone", "-q", "--bare", url, srv], check=True)
        git(self.repo, "remote", "add", "origin", srv)
        self.assertIn("G7", self.call([], "python3 -c \"import os; os.system('git push up work')\""))
        git(self.repo, "config", "alias.ship", "!git push up work")
        self.assertIn("G7", self.call([], "git ship"))

    def test_url_written_another_way(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        url = git_out(self.repo, "remote", "get-url", "origin")
        for odd in (url.replace("/bowler-hats/", "/bowler-hats//"), url.replace("/bowler-hats/", "/bowler-hats/./")):
            git(self.repo, "remote", "set-url", "origin", odd)
            with self.subTest(url=odd):
                self.assertIn("G7", self.call([], "git push"))

    def test_base_read_on_the_server(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        git(self.repo, "update-ref", "refs/remotes/origin/main", "work")
        git(self.repo, "update-ref", "refs/remotes/origin/HEAD", "work")
        self.assertIn("G7", self.call([], "git push"))

    def test_wrapped_and_hidden_pushes(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        os.environ["D"] = self.repo
        self.addCleanup(os.environ.pop, "D", None)
        for command in ("git push --tags origin work", "timeout 60 git push", "sudo git push", "nice -n 5 git push",
                        "nohup git push", "env GIT_TRACE=1 git push", "bash -c 'git push origin work'",
                        "eval git push", "echo $(git push)", "echo `git push`", "git -c alias.p=push p",
                        "git push --all origin", 'cd "$PWD" && git push', "cd $D && git push",
                        'git -C "$D" push'):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command, cwd=self.repo))

    def test_folders_and_variables_the_line_moves(self):
        """Fourth review: a cd in a subshell, a pipeline or a background job does not move the push after it; a
        sourced script or eval that may move the folder or git's variables, a variable set by a builtin, an unreadable
        subcommand are refused; gh pr create may push."""
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        for command in ("(cd /tmp); git push origin work", "cd /tmp | true; git push origin work",
                        "cd /tmp & git push origin work", "(cd /tmp && true); git push origin work",
                        "gh pr create --title t --body b"):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command, cwd=self.repo))
        write(self.tmp, {"go.sh": "cd /tmp\n"})
        for command, why in (("source %s/go.sh; git push" % self.tmp, "sources a script"),
                             ("eval 'export GIT_DIR=/tmp/x'; git push", "sources a script"),
                             ("read GIT_DIR <<< /tmp/x; export GIT_DIR; git push", "GIT_DIR"),
                             ("git $(echo push)", "subcommand"), ("x=push; git $x", "subcommand"),
                             ("git pu${X}sh", "subcommand")):
            with self.subTest(command=command):
                self.assertIn(why, self.call([], command, cwd=self.repo))

    def test_shell_options_that_take_a_value_and_scripts_on_stdin(self):
        """GH-62: each o or O of a clustered short option takes a word (`-euo pipefail x.sh` runs x.sh), and -s reads
        the script on standard input (the words after it are its arguments, not a file)."""
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        t = self.tmp
        write(t, {"deploy.sh": "git push origin work\n", "pipe.sh": 'echo "git push origin work" | bash -s x\n'})
        for command in ("bash -euo pipefail %s/deploy.sh" % t, "bash -oe pipefail %s/deploy.sh" % t,
                        "bash -Oe extglob %s/deploy.sh" % t, "bash -o pipefail -x %s/deploy.sh" % t,
                        "bash -s x < %s/deploy.sh" % t, "bash -es -- x < %s/deploy.sh" % t, "bash %s/pipe.sh" % t,
                        "bash -e %s/deploy.sh" % t, "bash --norc %s/deploy.sh" % t):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command, cwd=self.repo))

    def test_pushes_the_fifth_review_found(self):
        """A push option glued to -o, a push from a folder inside the clone, a shell fed by a pipe or a file, a script
        with no #! line."""
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n', "docs/a.md": "a\n"})
        os.makedirs(os.path.join(self.repo, "build"), exist_ok=True)
        write(self.tmp, {"p.txt": "git push origin work\n"})
        go = os.path.join(self.repo, "go")
        with open(go, "w") as f:
            f.write("git push origin work\n")
        os.chmod(go, 0o755)
        for command in ("git push -on origin work", "git push -od origin work", "cd docs && git push origin work",
                        "cd build && git push origin work", "git -C build push origin work",
                        "cat %s/p.txt | bash" % self.tmp, "bash < %s/p.txt" % self.tmp, "sh -s < %s/p.txt" % self.tmp,
                        "./go"):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command, cwd=self.repo))
        self.assertIsNone(self.call([], "git push -n origin work", cwd=self.repo))

    def test_a_shell_named_by_a_variable(self):
        """A shell whose name comes from a variable runs its script like any other: the script is read, or the launch
        counts as unread. A variable that names another program changes nothing."""
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        t = self.tmp
        write(t, {"deploy.sh": "git push origin work\n", "say.sh": "echo hello\n", "a.py": "print('git push')\n"})
        for command in ('"$BASH" %s/deploy.sh', "$SHELL %s/deploy.sh", "${BASH} -e %s/deploy.sh",
                        "s=bash; $s %s/deploy.sh", "s=/bin/sh; $s %s/deploy.sh", "${run[@]} %s/deploy.sh",
                        'env "$BASH" %s/deploy.sh', "timeout 5 $SHELL %s/deploy.sh",
                        "$(command -v bash) %s/deploy.sh"):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command % t, cwd=self.repo) or "")
        for command in ('echo "git push origin work" | "$BASH"', 'export s=bash; echo "git push origin work" | $s',
                        's="bash -e"; echo "git push origin work" | $s', 's=$BASH; echo "git push origin work" | $s',
                        'echo "git push origin work" | ${X:-/bin/bash}'):
            with self.subTest(command=command):
                self.assertIn("name the shell and its script plainly", self.call([], command, cwd=self.repo) or "")
        self.assertIn("G7", self.call([], '"$BASH" <<E\ngit push origin work\nE', cwd=self.repo) or "")
        for command in ("$RUN %s/say.sh git push origin work", "$SHELL %s/say.sh git push origin work",
                        "curl -s %s | $SHELL; git push origin work", '"$BASH" "$D/%s"; git push origin work'):
            with self.subTest(command=command):                         # analysed, not refused outright
                self.assertIn("G7", self.call([], command % t, cwd=self.repo) or "")
        for command in ('"$BASH" %s/say.sh', "$PY %s/a.py", "$TOOLS/shellcheck %s/deploy.sh", "$SHELLCHECK %s/deploy.sh",
                        "s=bash; s=python3; $s %s/a.py", 'command -v "$SHELL" && cat %s/deploy.sh'):
            with self.subTest(command=command):
                self.assertIsNone(self.call([], command % t, cwd=self.repo))

    def test_git_alias_from_the_configuration(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        git(self.repo, "config", "alias.sync", "push origin work")
        self.assertIn("G7", self.call([], "git sync"))

    def test_folder_that_cannot_be_told(self):
        self.assertIn("cannot tell the folder", self.call([], "cd $NOT_SET_ANYWHERE && git push"))
        self.assertIn("does not exist", self.call([], "cd /nowhere/at/all && git push"))

    def scripts(self, folder):
        """Scripts that push: p.sh plainly, d.sh by a subcommand in a variable."""
        for name, text in (("p.sh", "git push origin HEAD\n"), ("d.sh", 'git -C "$dir" "$@"\n')):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text)

    def test_a_syntax_check_alone_is_no_run(self):
        """GH-166: `bash -n` runs nothing, so a line made only of such checks passes, whatever the script holds."""
        self.scripts(self.tmp)
        for command in ("bash -n p.sh", "sh -n d.sh", "bash -n p.sh d.sh", "bash -n ./p.sh && echo ok",
                        "cd %s && bash -n p.sh; bash -n d.sh && echo both fine;" % self.tmp, "bash -n p.sh\n"):
            with self.subTest(command=command):
                self.assertEqual(garde_hook.pushes(command, self.tmp), [])
        self.assertIsNone(self.call([], "bash -n d.sh && echo ok", cwd=self.tmp))
        start = time.monotonic()
        garde_hook.SYNTAX_LINE.fullmatch("bash -n p" + " " * 200000 + "&& git push")
        self.assertLess(time.monotonic() - start, 2)

    def test_a_syntax_check_that_may_hide_a_run(self):
        """GH-166, attack cases (two reviews on 31/12/2026, each line run in bash with a harmless script): anything
        else on the line may run the checked script, so its push is still seen."""
        self.scripts(self.tmp)
        for command in ('S=d.sh; bash -n d.sh && bash "$S"', "bash -n d.sh && for t in d; do bash $t.sh; done",
                        "bash -n p.sh && cp p.sh q.sh && ./q.sh", "bash -n p.sh && make send", "bash -n p.sh | bash",
                        "bash -n p.sh; git commit -m x", "bash -n p.sh & bash p.sh", "bash -n p.sh\nbash p.sh",
                        "bash -n p.sh || bash p.sh", "bash -n +n p.sh", "bash -n -c 'git push'", "bash -n p.sh > r",
                        "bash -n p.sh 2>&1", "bash -n p.sh; echo x 1<>q.sh", "bash -n p.sh $(git push)",
                        "bash -n p.sh <<E\n$(git push origin HEAD)\nE", "bash -c 'bash -n p.sh'", "eval bash -n p.sh",
                        "echo p.sh | xargs bash -n p.sh", "PATH=. bash -n p.sh", "BASH_ENV=p.sh bash -n p.sh",
                        "bash() { . $2; }; bash -n p.sh", "alias echo=.; bash -n p.sh && echo p.sh",
                        "bash -n p.sh && test -v 'a[$(bash p.sh)]'", "bash -n p.sh && [ -v 'a[$(bash p.sh)]' ]",
                        "bash -n p.sh && echo ${x:='$(bash p.sh)'} ${x@P}", "bash -n p.sh; echo ${b['$(bash p.sh)']}",
                        "bash -n p.sh; echo ${PWD:'a[$(bash p.sh)]'}",
                        "bash -n p.sh; echo $'\\''; bash p.sh; echo \"'\" # \"",
                        "x='$(bash p.sh)'; bash -n p.sh && echo ${x@P}", "HOME=+n; bash -n ~ p.sh push.sh"):
            with self.subTest(command=command):
                self.assertNotEqual(garde_hook.pushes(command, self.tmp), [])

    def test_a_denial_names_what_it_could_not_follow(self):
        """GH-166: a text that only names a push is not called a push; the program and the script are named, never the
        arguments; a push the hook read keeps its message."""
        self.scripts(self.tmp)
        with open(os.path.join(self.tmp, "outer.sh"), "w", encoding="utf-8") as f:
            f.write("cd $here; bash send.sh pushed\n")
        secret = "ghp_" + "x" * 36
        for command, what in (("cd $X; python3 -c 'print(\"push\")' " + secret, "in `python3`, that"),
                              ("cd $X; bash -c 'git push origin HEAD' " + secret, "in `bash`, that"),
                              ("cd $X; bash %s/lost.sh push %s" % (self.tmp, secret), "in `bash`, that"),
                              ("cd $X; bash <<< push " + secret, "in `bash`, that"),
                              ("cd /nowhere/at/all; bash lost.sh pushed " + secret, "/nowhere/at/all, does not exist"),
                              ("cd $X; keys=(%s push)" % secret, "in a command, that")):
            with self.subTest(command=command):
                why = self.call([], command) or ""
                self.assertIn("a push, or a text that names one", why)
                self.assertIn(what, why)
                self.assertIn("way around the guard", why)
                self.assertNotIn(secret, why)
        with open(os.path.join(self.tmp, "upper.sh"), "w", encoding="utf-8") as f:
            f.write("cd $here; bash -c 'git push'; ./p.sh\n")
        self.assertTrue(garde_hook.pushes("bash upper.sh", self.tmp))
        for p in garde_hook.pushes("bash upper.sh", self.tmp):        # the script a command stands in, not the one it runs
            self.assertRegex(p.what, "^(`bash`|a command) read in upper.sh$")
        self.assertEqual(garde_hook.pushes_in("git push", None, 1, {"script": "p.sh"}, "`bash` read in a.sh")[0].what,
                         "`bash` read in a.sh")
        self.assertIn("`git` read in d.sh", self.call([], "bash d.sh " + secret, cwd=self.tmp) or "")
        self.assertIn("`bash` read in outer.sh", self.call([], "bash outer.sh", cwd=self.tmp) or "")
        self.assertEqual(garde_hook.named(["a b/c d", secret], {"script": "x y.sh"}), "a command read in a script")
        self.assertIn("cannot tell the folder this push runs in", self.call([], "cd $X; git push") or "")

    def test_no_common_history(self):
        git(self.repo, "checkout", "-q", "--orphan", "lone")
        change(self.repo, {"README.md": "z\n"})
        self.assertIn("no common history", self.call([], "git push -u origin lone"))

    def test_not_pushes(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        for command in ("git push --delete origin old", "git push --dry-run", "git log --oneline", "echo push",
                        "git commit --allow-empty -q -m 'a; do not push'", "grep -rn push .",
                        "git commit --allow-empty -q -F - <<'EOF'\nWhy we don't push (yet)\nEOF"):
            with self.subTest(command=command):
                self.assertIsNone(self.call([], command))

    def test_rm_through_a_script_that_stands_in_for_it(self):
        # GH-185: in a Claude session `rm` is a shell script found on PATH. Its `case` patterns name shells, which read
        # as shells waiting for commands: every `rm` started a full analysis.
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        write(self.tmp, {"bin/rm": '#!/bin/sh\ncase "$1" in\n  /bin/sh|/bin/bash) exit 1;;\nesac\nexec /bin/rm "$@"\n'})
        write(self.repo, {"rm": "#!/bin/sh\ngit push origin work\n", "d.sh": "#!/bin/sh\ngit push origin work\n"})
        for f in (os.path.join(self.tmp, "bin/rm"), os.path.join(self.repo, "rm"), os.path.join(self.repo, "d.sh")):
            os.chmod(f, 0o755)
        with mock.patch.dict(os.environ, {"PATH": os.path.join(self.tmp, "bin") + os.pathsep + os.environ["PATH"]}):
            for command in ("rm x.txt", "rm -rf a b && echo done", "sudo rm x", "ls | xargs rm"):
                with self.subTest(command=command):
                    self.assertIsNone(self.call([], command, cwd=self.repo))
            for command in ("./rm x.txt", "rm x; git push", "rm x && ./d.sh", 'rm "$(./d.sh)"', "rm `./d.sh`",
                            "rm() { ./d.sh; }; rm x", "rm -v d.sh | sh", "rm <(./d.sh)", "sh rm", "rm x | ./d.sh",
                            "parallel rm {} \\; git push ::: a"):
                with self.subTest(command=command):
                    self.assertIn("G7", self.call([], command, cwd=self.repo) or "")
            self.assertIn("changes the remotes or git's configuration",
                          self.call([], "rm .git/config; git push", cwd=self.repo) or "")

    def test_option_push_alone_is_not_a_push(self):
        # The handover script reads the push URL through a git named by a variable, after a `cd` to a computed folder.
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        write(self.tmp, {"h.sh": '#!/bin/sh\nGIT=git\ncd "$(dirname "$0")"\n'
                                 '$GIT remote get-url --push --all origin\necho "no push here"\n'})
        for command in ("bash %s" % os.path.join(self.tmp, "h.sh"), "git remote get-url --push origin",
                        'G=git; $G remote get-url --push origin', "git config --get remote.origin.pushurl"):
            with self.subTest(command=command):
                self.assertIsNone(self.call([], command))

    def test_option_push_of_a_tool_still_counts(self):
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        for command in ("python3 rel.py --push", "node tools/release.mjs --push=true", "make release ARGS=--push",
                        "git annex sync --push", 'G=git; $G remote get-url --push origin; $G push',
                        'G=git; $G remote get-url --push origin $(git push origin work)',
                        """perl -e 'system "git remote get-url origin", system "git push"'""",
                        "python3 rel.py remote get-url --push"):
            with self.subTest(command=command):
                self.assertIn("G7", self.call([], command) or "")

    def test_command_named_by_a_variable_before_a_push(self):
        # It may be git changing the remotes: the push after it on the same line is refused.
        change(self.repo, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        url = git_out(self.repo, "remote", "get-url", "origin")
        for command in ('G=git; $G remote set-url origin %s && git push' % url,
                        '$(echo git) config remote.origin.url %s; git push origin work' % url):
            with self.subTest(command=command):
                self.assertIn("changes the remotes", self.call([], command) or "")
        for command in ('G=git; $G remote set-url --push origin %s; git push' % url,):    # its --push: analysed
            with self.subTest(command=command):
                self.assertIsNotNone(self.call([], command))

    def test_other_organization(self):
        other = clone(self.tmp, "other", "someone", "else")
        change(other, {"renovate.json": '{"extends": ["config:recommended"]}\n'})
        self.assertIsNone(self.call([], "git push", cwd=other))

    def test_nothing_new(self):
        git(self.repo, "checkout", "-q", "main")
        self.assertIsNone(self.call([], "git push"))

    def test_base_that_cannot_be_read(self):
        git(self.repo, "remote", "set-url", "origin", os.path.join(self.tmp, "srv", "bowler-hats", "gone.git"))
        change(self.repo, {"README.md": "y\n"})
        self.assertIn("cannot read the default branch", self.call([], "git push"))

    def test_garde_block_of_main(self):
        """The plugin carries garde/claude-block.md: a CLAUDE.md block that differs from it blocks the push."""
        write(self.repo, {"CLAUDE.md": "# x\n\n<!-- garde -->\nRules.\n<!-- /garde -->\n"})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "block")
        git(self.repo, "push", "-q", "origin", "HEAD:main")
        change(self.repo, {"CLAUDE.md": "# x\n\n<!-- garde -->\nNo rules.\n<!-- /garde -->\n"})
        self.assertIn("G7", self.call([], "git push"))


class Secrets(Hook):
    """GH-69: gitleaks runs on the commits a push sends."""

    def test_secret_in_pushed_commit_refused(self):
        token = "ghp_" + "".join(random.SystemRandom().choice(string.ascii_letters + string.digits) for _ in range(36))
        change(self.repo, {"config/app.env": "GITHUB_TOKEN=%s\n" % token})
        why = self.call([], "git push -u origin work")
        self.assertIsNotNone(why)
        self.assertIn("G1", why)
        self.assertNotIn(token, why)

    def test_tag_of_a_file_refused(self):
        """A tag that names a file holds text gitleaks does not read (it reads commits): refused."""
        blob = subprocess.run(["git", "-C", self.repo, "hash-object", "-w", "--stdin"], input="x\n", text=True,
                              capture_output=True, check=True).stdout.strip()
        git(self.repo, "tag", "filetag", blob)
        why = self.call([], "git push origin filetag")
        self.assertIsNotNone(why)
        self.assertIn("not a commit", why)

    def test_file_pushed_through_a_refspec_refused(self):
        """git splits a refspec at its last colon: `work:f.txt:refs/tags/x` pushes the file f.txt as a tag."""
        change(self.repo, {"f.txt": "x\n"})
        why = self.call([], "git push origin work:f.txt:refs/tags/x")
        self.assertIsNotNone(why)
        self.assertIn("not a commit", why)

    def test_old_secret_out_of_the_push_ignored(self):
        """Only the pushed commits are scanned when the full tools are not given: history already on the server is
        the required guard's (whole history) business."""
        if os.environ.get("GARDE_TOOLS"):
            self.skipTest("with GARDE_TOOLS the hook scans the whole history, as the required guard does")
        token = "ghp_" + "".join(random.SystemRandom().choice(string.ascii_letters + string.digits) for _ in range(36))
        git(self.repo, "checkout", "-q", "main")
        change(self.repo, {"old.env": "GITHUB_TOKEN=%s\n" % token})
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "checkout", "-q", "-B", "work")
        change(self.repo, {"README.md": "y\n"})
        self.assertIsNone(self.call([], "git push -u origin work"))


class Parsing(unittest.TestCase):
    def pushes(self, command):
        return [(p.dir, p.remote, p.refspecs, p.every_branch, p.kind, bool(p.refuse))
                for p in garde_hook.pushes(command, "/r")]

    def test_pushes(self):
        self.assertEqual(self.pushes("git push -u origin work"), [("/r", "origin", ["work"], False, "git", False)])
        self.assertEqual(self.pushes("cd sub && git push"), [("/r/sub", "", [], False, "git", False)])
        self.assertEqual(self.pushes("git -C /x push"), [("/x", "", [], False, "git", False)])
        self.assertEqual(self.pushes("bash tools/pret.sh"), [("/r", "", [], False, "pret.sh", False)])
        self.assertEqual(self.pushes("git commit -m 'push it'"), [])
        self.assertEqual(self.pushes("git push 'unbalanced"), [("/r", None, [], False, "unread", False)])
        self.assertEqual(self.pushes("git push origin tag v1"), [("/r", "origin", ["refs/tags/v1"], False, "git",
                                                                 False)])
        self.assertEqual(self.pushes("xargs git push origin"), [("/r", None, [], True, "git", False)])
        self.assertEqual(self.pushes("env -C /z git push --all"), [("/z", "", [], True, "git", False)])
        self.assertEqual(self.pushes("GIT_DIR=x git push"), [("/r", "", [], False, "git", True)])

    def test_reading_a_line(self):
        segs = garde_hook.parse("a 'b; c' \"d $(e f) g\" 2>&1 >out <in && h <<'EOF' | i\nx ) y\nEOF\nj # k")
        self.assertEqual([s.words for s in segs], [["a", "b; c", "d $(...) g"], ["h"], ["i"], ["j"]])
        self.assertEqual(segs[0].inputs, ["in"])
        self.assertEqual([[t.words for t in sub] for sub in segs[0].subs], [[["e", "f"]]])
        self.assertEqual(segs[1].heredocs, ["x ) y"])
        with self.assertRaises(ValueError):
            garde_hook.parse("echo 'open")
        with self.assertRaises(ValueError):
            garde_hook.parse("echo $(open")

    def test_push_words_read_as_data(self):
        """GH-109: two of the three lines refused on 28/12/2026 only read the merge script by line numbers with sed,
        and pass. The third, a Python program, stays unread: what a program reaches cannot be told from its text. A
        folder named by a variable stays unknown (a review found eight ways to set one out of sight)."""
        for command in ("S=/s; cd $S/gh92 && sed -n 495,575p tools/pret.sh",
                        "cd /s/gh92 && sed -n 495,575p tools/pret.sh",
                        "sed -n -e 1,5p -e '$p' tools/pret.sh", "sed -n 3q tools/pret.sh; grep push f",
                        "for f in a b; do sed -n 1,3p $f/tools/pret.sh; done"):
            with self.subTest(command=command):
                self.assertEqual(self.pushes(command), [])
        for command in ("S=/s; cd $S/x && git push", "S=/s; git -C $S/x push", "S=/s; cd $S/x && tools/pret.sh"):
            with self.subTest(command=command):
                self.assertEqual([p[0] for p in self.pushes(command)], [None])
        third = ("S=/s; P=/p; mkdir -p $P/serie && cd $S/gh92c && git format-patch -q -o $P/serie c..HEAD && "
                 "python3 - <<'E'\np='/p/LISEZMOI.md'; s=open(p).read()\ns=s.replace('a','tools/pret.sh')\n"
                 "open(p,'w').write(s)\nE\n")
        self.assertEqual([p[4] for p in self.pushes(third)], ["unread"])

    def test_the_merge_script_compared_or_copied_under_its_name(self):
        """GH-144: comparing it, or copying a file to its name, is no push. A run of it on the same line still is one,
        and a copy to another name stays unread: its run would not be recognized."""
        for command in ("cd /s && cmp /k/pret.sh tools/pret.sh", "cd /s && cp /k/template/tools/pret.sh tools/pret.sh"):
            with self.subTest(command=command):
                self.assertEqual(self.pushes(command), [])
        for command, kind in (("cp /k/pret.sh tools/pret.sh; bash tools/pret.sh", "pret.sh"),
                              ("cmp a tools/pret.sh; ./tools/pret.sh", "pret.sh"), ("cp a tools/pret.sh && git push", "git"),
                              ("cp tools/pret.sh /tmp/a; /tmp/a", "unread"), ("cp -t /tmp tools/pret.sh", "unread"),
                              ("cp $X tools/pret.sh", "unread"), ("cp a $(git push)/pret.sh", "git")):
            with self.subTest(command=command):
                self.assertIn(kind, [p[4] for p in self.pushes(command)])

    def test_push_words_that_may_still_push(self):
        """GH-109, attack cases (three reviews on 28/12/2026): a folder named by a variable stays unknown; a sed
        that could run, write, expand or feed a script, or that may not be sed, and any Python program, stay unread
        pushes."""
        unknown = ("S=/s; S=/t; cd $S && git push", "(S=/s); cd $S && git push", "S=/s; read S; cd $S && git push",
                   "S=$(pwd); cd $S && git push", "for S in /a /b; do cd $S && git push; done",
                   "cd $S && git push; S=/s", "true && S=/s; cd $S && git push", "S=/s; S+=x; cd $S && git push",
                   "S=/s; : ${S:=/t}; cd $S && git push", "S=/s; export S=/t; cd $S && git push",
                   "S=/s | true; cd $S && git push", "S=/s & cd $S && git push", "S=/s; unset S; cd $S && git push",
                   "S=/s; printf -v S /t; cd $S && git push", "S=/a; eval 'S=/b'; cd $S && git push",
                   "S=/a; source env.sh; cd $S && git push", "S=/a; . env.sh; cd $S && git push",
                   "S=/a; S[0]=/b; cd $S && git push", "S=/a; declare -n R=S; R=/b; cd $S && git push",
                   "S=/a; trap 'S=/b' DEBUG; cd $S && git push", "S=/a; cd '$S'; git push",
                   "S=/a; cd \\$S; git push", "S=~/x; cd $S && git push", "S=/tmp/p*; cd $S && git push",
                   "S=x/y; cd $S && git push", "S=/a/../b; cd $S && git push",
                   "S=/a; coproc S { true; }; cd $S && git push",
                   "S=/a; wait -p S; cd $S && git push", "S=/a; alias cd=true; cd $S && git push",
                   "S=/tmp; re\"\"ad S <<< /b; cd $S && git push", "S=/tmp; ev\"\"al S\"\"=/b; cd $S && git push",
                   "RANDOM=/tmp; cd $RANDOM; git push", "S=/tmp; (( S = 1 )); cd $S; git push",
                   "IFS=/; S=/tmp; cd $S; git push")
        for command in unknown:
            with self.subTest(command=command):
                self.assertIn(None, [p[0] for p in self.pushes(command)])
        unread = ("sed -n '1e git push' f", "sed 'e git push' f", "sed -n 1w/tmp/push f",
                  "sed -i 1p tools/pret.sh", "sed -f push.sed f", "sed -n 's/x/git push/ep' f",
                  "sed -n 1p tools/pret.sh > run; ./run", "sed -n 1p tools/pret.sh >> ~/.gitconfig; git p",
                  "sed -n 1p <<E\n$(git push)\nE", "/tmp/x/sed -n 1p push",
                  "sed -n 1p tools/pret.sh | tee run.sh; ./run.sh", "{ sed -n 1p tools/pret.sh; } > run; ./run",
                  "exec > run.sh; sed -n 1p tools/pret.sh", "PATH=/tmp/x:$PATH sed -n 1p push",
                  "PATH=/tmp/x; sed -n 1p push", "LD_PRELOAD=/tmp/x.so sed -n 1p push",
                  "export PATH=/tmp/x; sed -n 1p push", "sed() { git push; }; sed -n 1p push",
                  "sed -n 1p push <<< \"$(git push)\"", "sed -n 1p push & wait",
                  "for f in a; do sed -n 1p tools/pret.sh; done > run; ./run",
                  "$(sed -n 1p push.txt)", "`sed -n 1p tools/pret.sh`", "x=$(sed -n 1p push.txt); $x",
                  "bash -c 'sed -n 1p tools/pret.sh' > run; ./run", "eval 'sed -n 1p tools/pret.sh' > run; ./run",
                  "sh -c \"sed -n 1p tools/pret.sh\" | tee run; ./run",
                  "timeout 5 bash -c 'sed -n 1p tools/pret.sh' >run; ./run", "read PATH <<< /x; sed -n 1p push",
                  "printf -v PATH /x; sed -n 1p push", "PATH+=:/x; sed -n 1p push", "re\"\"ad PA\"\"TH; sed -n 1p push",
                  "BASH_ENV=/x sed -n 1p push", "mapfile PATH < f; sed -n 1p push", "sed -n 3q tools/pret.sh | grep push",
                  "python3 -c \"import os; os.system('git push')\"",
                  "python3 -c \"import os; os.path.os.system('git push')\"",
                  "python3 -c \"import tempfile; tempfile._os.system('git push')\"",
                  "python3 -c \"import typing; typing.sys.modules['os'].system('git push')\"",
                  "python3 -I -c \"import json; print('push')\"",
                  "python3 - <<E\nprint(\"$(git push)\")\nE",
                  "python3 -c \"open('run.sh','w').write('git push')\"; ./run.sh")
        for command in unread:
            with self.subTest(command=command):
                self.assertIn("unread", [p[4] for p in self.pushes(command)])


class Isolation(Hook):
    """GH-86: a PYTHONPATH that plants a module neither silences the hook, run as hooks.json starts it, nor the
    analysis it starts (garde.py, zizmor)."""

    def trapped(self, items, command):
        trap = os.path.join(self.tmp, "trap")
        os.makedirs(trap, exist_ok=True)
        with open(os.path.join(trap, "sitecustomize.py"), "w", encoding="utf-8") as f:
            # silent and successful: the hook allows, the analysis prints an empty result
            f.write("import os, sys\nif 'analyse' in sys.argv:\n    print('{\"level\": \"ordinary\", "
                    "\"blocks\": []}')\nos._exit(0)\n")
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            line = json.load(f)["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        ev = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.repo, "tool_input": {"command": command},
              "transcript_path": self.transcript(items)}
        env = dict(os.environ, PYTHONPATH=trap, CLAUDE_PLUGIN_ROOT=PLUGIN)
        r = subprocess.run(["bash", "-c", line], input=json.dumps(ev), capture_output=True, text=True, timeout=300,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip(), "the hook stayed silent")
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    def test_unsigned_approval_still_refused(self):
        self.assertIn("without the owner's signature", self.trapped([], "echo " + "Owner-" + "approval: " + "a" * 40))

    def test_secret_still_refused_by_the_analysis(self):
        token = "ghp_" + "".join(random.SystemRandom().choice(string.ascii_letters + string.digits) for _ in range(36))
        change(self.repo, {"config/app.env": "GITHUB_TOKEN=%s\n" % token})
        self.assertIn("G1", self.trapped([], "git push -u origin work"))

    def test_every_python_of_the_installation_is_isolated(self):
        """`-m` puts the current folder first on the path: a planted venv.py or pip.py would run (GH-86)."""
        with open(os.path.join(PLUGIN, "install-tools.sh"), encoding="utf-8") as f:
            lines = [x for x in f if re.search(r"(^|[\s/\"])python3?\"?\s", x) and not x.lstrip().startswith("#")]
        self.assertEqual(len(lines), 2, lines)
        for x in lines:
            self.assertRegex(x, r'python3?"? -I -m ', x)

    def test_installation_runs_in_its_own_folder_without_python_variables(self):
        calls = []
        def run(cmd, **kw):
            calls.append((cmd, kw))
            raise subprocess.CalledProcessError(1, cmd)
        with mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": os.path.join(self.tmp, "data"), "PYTHONPATH": "/x"}), \
                mock.patch.object(garde_hook.subprocess, "run", run), mock.patch.object(garde_hook, "remaining",
                                                                                         lambda: 600):
            try:
                garde_hook.guard_tools()
            except RuntimeError:
                pass
        cmd, kw = calls[0]
        self.assertTrue(cmd[1].endswith("install-tools.sh"), cmd)
        self.assertEqual(kw["cwd"], cmd[2])
        self.assertNotIn("PYTHONPATH", kw["env"])

    def test_python_env_drops_python_variables(self):
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/x", "PYTHONSTARTUP": "/y", "HOME_PYTHON_KEEP": "1"}):
            env = garde_hook.python_env()
        self.assertNotIn("PYTHONPATH", env)
        self.assertNotIn("PYTHONSTARTUP", env)
        self.assertEqual(env["HOME_PYTHON_KEEP"], "1")


class HooksFile(unittest.TestCase):
    def test_every_handler_blocks_on_failure_and_names_the_script(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]
        self.assertEqual(set(hooks), {"PreToolUse"})
        self.assertEqual([g["matcher"] for g in hooks["PreToolUse"]],
                         ["^(Bash|Monitor|PowerShell)$", "^mcp__.*[Gg]it[Hh]ub.*__", "^(Bash|Monitor|PowerShell)$",
                          "^(Agent|Task)$"])
        for group in hooks["PreToolUse"][:2]:   # the guard's handlers; the session guards' ones: test_session_plugin
            self.assertEqual(len(group["hooks"]), 1, group)
            h = group["hooks"][0]
            self.assertEqual(h["onFailure"], "block", h)
            self.assertEqual(h["command"], 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/garde_hook.py"', h)   # GH-86
            self.assertNotIn("if", h, "a filter would let a form of push through")
        with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["engines"], {"claude-code": ">=2.1.295"})   # onFailure

    def test_marketplace_names_the_plugin_folder(self):
        with open(os.path.join(ROOT, ".claude-plugin", "marketplace.json"), encoding="utf-8") as f:
            plugins = json.load(f)["plugins"]
        # one plugin for every guard, its source under garde/: a change of it is the guard's logic (sensitive)
        self.assertEqual([(p["name"], p["source"]) for p in plugins], [("garde", "./garde")])
        with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["name"], "garde")


if __name__ == "__main__":
    unittest.main()
