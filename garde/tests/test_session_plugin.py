"""Tests of the session guards of the `garde` plugin (garde/hooks/session_guard.py): their handler, the judgment of a subagent start,
the lookup of agent definitions, the journal, and the promise never to block nor speak.

Run: python3 -m unittest discover -s garde/tests -p 'test_session_plugin.py' -v   (standard library only).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PLUGIN = os.path.join(ROOT, "garde")
HOOK = os.path.join(PLUGIN, "hooks", "session_guard.py")
sys.path.insert(0, os.path.join(PLUGIN, "hooks"))
import session_guard  # noqa: E402  (no longer started by hooks.json: goes with its tests in the next change)

MODEL_HOOK = os.path.join(PLUGIN, "hooks", "subagent_model.py")

BAN = "No subagent, and no advisor."


def agent(**inp):
    return {"hook_event_name": "PreToolUse", "tool_name": "Agent", "session_id": "0123456789abcdef",
            "cwd": "/nonexistent", "tool_input": inp}


def run(event, env=None, raw=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run([sys.executable, "-I", HOOK], input=raw if raw is not None else json.dumps(event),
                          capture_output=True, text=True, env=e, timeout=30)


def write_agent(folder, name, **front):
    os.makedirs(folder, exist_ok=True)
    body = "".join("%s: %s\n" % kv for kv in front.items())
    with open(os.path.join(folder, name + ".md"), "w", encoding="utf-8") as f:
        f.write("---\nname: %s\ndescription: \"a test agent: model, effort\"\n%s---\nBody.\n" % (name, body))


class Isolated(unittest.TestCase):
    """Every judgment runs with an empty configuration folder, so that the machine's agents do not count."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf = os.path.join(self.tmp.name, "conf")
        os.makedirs(self.conf)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.conf})
        p.start()
        self.addCleanup(p.stop)

    def judge(self, ev):
        return {c: (v, r) for c, v, r in session_guard.judge(ev)}


class Judgment(Isolated):
    def test_everything_named(self):
        j = self.judge(agent(subagent_type="general-purpose", model="opus", effort="high", prompt=BAN))
        self.assertEqual(j, {"delegation": ("0", "type general-purpose"), "appel-sous-agent": ("0", "type general-purpose")})

    def test_default_type_without_model_nor_effort(self):
        j = self.judge(agent(prompt=BAN))
        self.assertEqual(j["delegation"], ("1", "type general-purpose, model not named"))
        self.assertEqual(j["appel-sous-agent"], ("1", "type general-purpose, effort not named"))

    def test_fable_by_the_call(self):
        for m in ("fable", "Fable", "claude-fable-5-2"):
            self.assertEqual(self.judge(agent(model=m, effort="low", prompt=BAN))["delegation"],
                             ("1", "type general-purpose, model Fable"), m)

    def test_ban_needs_both_marks(self):
        for prompt, ok in ((BAN, True), ("Aucun sous-agent ; pas d'advisor.", True), ("sans sous-agent ni advisor", True),
                           ("No subagents. Advisor: none.", True), ("No subagent.", False), ("No advisor.", False),
                           ("", False)):
            v, r = self.judge(agent(model="haiku", effort="low", prompt=prompt))["appel-sous-agent"]
            self.assertEqual(v, "0" if ok else "1", prompt)
            if not ok:
                self.assertIn("no ban on subagents and the advisor in the prompt", r)

    def test_fork_runs_on_its_parent(self):
        j = self.judge(agent(subagent_type="fork", prompt="anything"))
        self.assertEqual(j, {"delegation": ("0", "type fork"), "appel-sous-agent": ("0", "type fork")})

    def test_fable_named_on_a_fork_still_counts(self):
        self.assertEqual(self.judge(agent(subagent_type="fork", model="fable"))["delegation"][0], "1")

    def test_other_tools_and_events_write_nothing(self):
        self.assertEqual(session_guard.judge({"tool_name": "Bash", "tool_input": {"command": "ls"}}), [])
        self.assertEqual(session_guard.judge(dict(agent(), hook_event_name="PostToolUse")), [])

    def test_task_is_judged_like_agent(self):
        ev = dict(agent(model="sonnet", effort="low", prompt=BAN), tool_name="Task")
        self.assertEqual(self.judge(ev)["delegation"][0], "0")


    def test_same_judgment_as_the_original_on_its_edge_cases(self):
        # the key `effort` counts even when empty, a blank model counts as named, the ban needs no word boundary
        self.assertEqual(self.judge(agent(model="haiku", effort=None, prompt=BAN))["appel-sous-agent"][0], "0")
        self.assertEqual(self.judge(agent(model="  ", effort="low", prompt=BAN))["delegation"][0], "0")
        self.assertEqual(self.judge(agent(model="haiku", effort="low", prompt="no sub-agentic work, no advisor"))
                         ["appel-sous-agent"][0], "0")

    def test_event_without_its_name_writes_nothing(self):
        ev = agent(model="haiku")
        del ev["hook_event_name"]
        self.assertEqual(session_guard.judge(ev), [])

    def test_input_that_is_not_an_object_is_a_failure(self):
        with self.assertRaises(ValueError):
            session_guard.judge(dict(agent(), tool_input=[1]))


class Definitions(Isolated):
    def test_user_agent_fixes_model_and_effort(self):
        write_agent(os.path.join(self.conf, "agents"), "reader", model="haiku", effort="low")
        j = self.judge(agent(subagent_type="reader", prompt=BAN))
        self.assertEqual(j["delegation"], ("0", "type reader, model from its definition"))
        self.assertEqual(j["appel-sous-agent"], ("0", "type reader"))

    def test_inherit_is_not_named(self):
        write_agent(os.path.join(self.conf, "agents"), "reader", model="inherit")
        self.assertEqual(self.judge(agent(subagent_type="reader", prompt=BAN))["delegation"],
                         ("1", "type reader, model not named"))

    def test_fable_in_the_definition(self):
        write_agent(os.path.join(self.conf, "agents"), "reader", model="fable", effort="low")
        self.assertEqual(self.judge(agent(subagent_type="reader", prompt=BAN))["delegation"],
                         ("1", "type reader, model Fable, model from its definition"))

    def test_the_call_wins_over_the_definition(self):
        write_agent(os.path.join(self.conf, "agents"), "reader", model="fable", effort="low")
        self.assertEqual(self.judge(agent(subagent_type="reader", model="haiku", prompt=BAN))["delegation"],
                         ("0", "type reader"))

    def test_project_agent_before_user_agent(self):
        proj = os.path.join(self.tmp.name, "proj")
        subprocess.run(["git", "init", "-q", proj], check=True)
        write_agent(os.path.join(proj, ".claude", "agents"), "reader", model="sonnet", effort="low")
        write_agent(os.path.join(self.conf, "agents"), "reader", model="fable", effort="low")
        ev = agent(subagent_type="reader", prompt=BAN)
        ev["cwd"] = os.path.join(proj)
        self.assertEqual(self.judge(ev)["delegation"][0], "0")

    def test_agents_folder_of_a_subfolder_of_the_project(self):
        proj = os.path.join(self.tmp.name, "proj")
        sub = os.path.join(proj, "pkg", "inner")
        os.makedirs(sub)
        subprocess.run(["git", "init", "-q", proj], check=True)
        write_agent(os.path.join(proj, "pkg", ".claude", "agents"), "reader", model="sonnet", effort="low")
        ev = agent(subagent_type="reader", prompt=BAN)
        ev["cwd"] = sub
        self.assertEqual(self.judge(ev)["delegation"][0], "0")

    def test_definition_that_is_not_a_regular_file_is_not_read(self):
        folder = os.path.join(self.conf, "agents")
        os.makedirs(folder)
        os.mkfifo(os.path.join(folder, "reader.md"))   # reading it would hang the hook
        self.assertEqual(self.judge(agent(subagent_type="reader", prompt=BAN))["delegation"][0], "1")

    def test_marketplace_sources_do_not_count(self):
        write_agent(os.path.join(self.conf, "plugins", "marketplaces", "market", "tools", "agents"), "runner",
                    model="haiku", effort="low")
        self.assertEqual(self.judge(agent(subagent_type="tools:runner", prompt=BAN))["delegation"][0], "1")

    def test_cwd_that_is_not_a_string(self):
        ev = agent(subagent_type="reader", prompt=BAN)
        ev["cwd"] = 12
        self.assertEqual(self.judge(ev)["delegation"][0], "1")

    def test_definition_found_by_frontmatter_name(self):
        folder = os.path.join(self.conf, "agents")
        os.makedirs(folder)
        with open(os.path.join(folder, "other-file.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: reader\nmodel: 'sonnet'\neffort: \"low\"\n---\n")
        self.assertEqual(self.judge(agent(subagent_type="reader", prompt=BAN))["appel-sous-agent"][0], "0")

    def test_plugin_agent_by_manifest_name(self):
        root = os.path.join(self.conf, "plugins", "synced", "org", "0f0e-some-id")
        os.makedirs(os.path.join(root, ".claude-plugin"))
        with open(os.path.join(root, ".claude-plugin", "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "tools"}, f)
        write_agent(os.path.join(root, "agents"), "runner", model="sonnet", effort="medium")
        j = self.judge(agent(subagent_type="tools:runner", prompt=BAN))
        self.assertEqual(j["delegation"], ("0", "type tools:runner, model from its definition"))
        self.assertEqual(j["appel-sous-agent"][0], "0")

    def test_plugin_agent_by_folder_name(self):
        write_agent(os.path.join(self.conf, "plugins", "cache", "market", "tools", "1.0.0", "agents"), "runner",
                    model="haiku")
        j = self.judge(agent(subagent_type="tools:runner", prompt=BAN))
        self.assertEqual(j["delegation"][0], "0")
        self.assertEqual(j["appel-sous-agent"], ("1", "type tools:runner, effort not named"))

    def test_mechanical_agent_of_this_plugin(self):
        # The plugin as Claude Code installs it: the call names neither model nor effort, the definition fixes both.
        root = os.path.join(self.conf, "plugins", "cache", "bowler-hats", "garde", "abc123")
        shutil.copytree(PLUGIN, root, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        j = self.judge(agent(subagent_type="garde:mecanique", prompt=BAN))
        self.assertEqual(j["delegation"], ("0", "type garde:mecanique, model from its definition"))
        self.assertEqual(j["appel-sous-agent"], ("0", "type garde:mecanique"))

    def test_mechanical_agent_from_the_running_copy(self):
        # No install under the configuration folder (`--plugin-dir`, say): the running copy's own agents still count.
        j = self.judge(agent(subagent_type="garde:mecanique", prompt=BAN))
        self.assertEqual(j["delegation"], ("0", "type garde:mecanique, model from its definition"))
        self.assertEqual(j["appel-sous-agent"], ("0", "type garde:mecanique"))

    def test_unknown_agent_of_this_plugin_is_not_named(self):
        j = self.judge(agent(subagent_type="garde:nothing", prompt=BAN))
        self.assertEqual(j["delegation"], ("1", "type garde:nothing, model not named"))

    def test_plugin_agent_of_another_plugin_does_not_count(self):
        write_agent(os.path.join(self.conf, "plugins", "cache", "market", "other", "agents"), "runner", model="haiku")
        self.assertEqual(self.judge(agent(subagent_type="tools:runner", prompt=BAN))["delegation"][0], "1")

    def test_built_in_type_has_no_definition(self):
        self.assertEqual(self.judge(agent(subagent_type="Explore", prompt=BAN))["delegation"],
                         ("1", "type Explore, model not named"))

    def test_unreadable_definition_is_skipped(self):
        folder = os.path.join(self.conf, "agents")
        os.makedirs(folder)
        with open(os.path.join(folder, "reader.md"), "wb") as f:
            f.write(b"\xff\xfe not text")
        self.assertEqual(self.judge(agent(subagent_type="reader", prompt=BAN))["delegation"][0], "1")


class NeverBlocksNorSpeaks(Isolated):
    def journal(self):
        return os.path.join(self.tmp.name, "state", "j.tsv")

    def test_lines_written_and_nothing_said(self):
        p = run(agent(subagent_type="general-purpose", prompt="x"),
                {"SESSION_GUARDS_JOURNAL": self.journal(), "CLAUDE_CONFIG_DIR": self.conf})
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
        with open(self.journal(), encoding="utf-8") as f:
            rows = [line.rstrip("\n").split("\t") for line in f]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(len(row), 7, row)
            self.assertRegex(row[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertEqual((row[1], row[4]), ("observation", ""))
            self.assertTrue(row[5].startswith("session 01234567 ; type general-purpose"), row)
        self.assertEqual([(r[2], r[3]) for r in rows], [("hook delegation", "1"), ("hook appel-sous-agent", "1")])
        self.assertEqual(os.stat(self.journal()).st_mode & 0o777, 0o600)

    def test_default_journal_under_xdg_state(self):
        state = os.path.join(self.tmp.name, "xdg")
        env = {"XDG_STATE_HOME": state, "CLAUDE_CONFIG_DIR": self.conf}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("SESSION_GUARDS_JOURNAL", None)
            self.assertEqual(session_guard.journal_path(), os.path.join(state, "bowler-hats", "session-guards.tsv"))

    def test_broken_input_is_a_skip_line(self):
        for raw in ("not json", "[1, 2]", "\x00", '{"hook_event_name": "PreToolUse", "tool_name": "Agent", "tool_input": [1]}'):
            p = run(None, {"SESSION_GUARDS_JOURNAL": self.journal(), "CLAUDE_CONFIG_DIR": self.conf}, raw=raw)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), raw)
        with open(self.journal(), encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count("observation\thook observation\tskip"), 4)

    def test_unwritable_journal_still_exits_zero(self):
        blocker = os.path.join(self.tmp.name, "file")
        open(blocker, "w").close()
        p = run(agent(), {"SESSION_GUARDS_JOURNAL": os.path.join(blocker, "j.tsv"), "CLAUDE_CONFIG_DIR": self.conf})
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_tabs_and_newlines_in_the_input_stay_on_one_line(self):
        p = run(agent(subagent_type="a\tb\nc\x1b[31m", prompt="x"), {"SESSION_GUARDS_JOURNAL": self.journal(),
                                                              "CLAUDE_CONFIG_DIR": self.conf})
        self.assertEqual(p.returncode, 0)
        with open(self.journal(), encoding="utf-8") as f:
            rows = [line.rstrip("\n").split("\t") for line in f]
        self.assertEqual([len(r) for r in rows], [7, 7])
        self.assertNotIn("\x1b", "".join("".join(r) for r in rows))


class SubagentModel(unittest.TestCase):
    def run_hook(self, text):
        p = subprocess.run([sys.executable, "-I", MODEL_HOOK], input=text, capture_output=True, text=True, timeout=30)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def test_a_fable_model_is_refused(self):
        for tool in ("Agent", "Task"):
            for model in ("fable", "claude-fable-5-2", "Fable"):
                with self.subTest(tool=tool, model=model):
                    out = json.loads(self.run_hook(json.dumps({"tool_name": tool, "tool_input": {"model": model}})))
                    self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                    self.assertIn("opus", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_anything_else_passes_in_silence(self):
        for event in ({"tool_input": {"model": "opus", "prompt": "compare with fable"}}, {"tool_input": {}}, {}, [],
                      {"tool_input": [1]}, {"tool_input": {"model": None}}):
            with self.subTest(event=event):
                self.assertEqual(self.run_hook(json.dumps(event)), "")
        self.assertEqual(self.run_hook("not json"), "")


class Manifest(unittest.TestCase):
    def test_hooks_file(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]
        self.assertEqual(set(hooks), {"PreToolUse", "SessionStart"})
        [group] = [g for g in hooks["PreToolUse"] if "subagent_model" in json.dumps(g)]
        self.assertEqual(group["matcher"], "^(Agent|Task)$")
        [h] = group["hooks"]
        self.assertEqual(h["command"], 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/subagent_model.py"')
        self.assertNotIn("async", h)                  # an asynchronous hook cannot refuse
        self.assertLessEqual(h["timeout"], 10)
        self.assertEqual(h["onFailure"], "continue")  # a broken hook never blocks a call

    def test_manifest_has_no_version(self):
        with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual(m["name"], "garde")          # one plugin for every guard, never one per guard
        self.assertNotIn("version", m)                # the commit is the version: every merge reaches the sessions
        self.assertEqual(m["engines"], {"claude-code": ">=2.1.295"})

    def test_agents_fix_their_model_effort_and_tools(self):
        for name, model, effort in (("mecanique", "sonnet", "medium"), ("relecteur", "opus", "high")):
            with self.subTest(agent=name), open(os.path.join(PLUGIN, "agents", name + ".md"), encoding="utf-8") as f:
                front = f.read().split("---\n")[1]
                for line in ("name: " + name, "model: " + model, "effort: " + effort):
                    self.assertIn(line + "\n", front)
                self.assertEqual(front.split("tools:\n")[1], '- "Read"\n- "Grep"\n- "Glob"\n- "Bash"\n- "Write"\n')

    def test_standard_library_only(self):
        with open(MODEL_HOOK, encoding="utf-8") as f:
            src = f.read()
        imports = {line.split()[1].split(".")[0] for line in src.splitlines() if line.startswith(("import ", "from "))}
        self.assertEqual(imports - set(sys.stdlib_module_names), set())


class NpmAge(unittest.TestCase):
    """The session-start check of npm (hooks/npm_age.py): one line when npm would ignore the delay, nothing otherwise."""
    SCRIPT = os.path.join(PLUGIN, "hooks", "npm_age.py")

    def run_with(self, npm):
        with tempfile.TemporaryDirectory() as d:
            if npm is not None:
                path = os.path.join(d, "npm")
                with open(path, "w", encoding="utf-8") as f:
                    f.write("#!/bin/sh\n" + npm)
                os.chmod(path, 0o755)
            env = {"PATH": d, "HOME": d}
            p = subprocess.run([sys.executable, "-I", self.SCRIPT], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def test_old_npm_says_one_line(self):
        out = self.run_with('[ "$1" = --version ] && echo 10.9.9 || echo 3\n')
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn("npm 10.9.9 ignores min-release-age", out)

    def test_npm_without_delay_says_one_line(self):
        for age in ("null", "0", "", "x"):
            out = self.run_with(f'[ "$1" = --version ] && echo 11.21.3 || echo "{age}"\n')
            self.assertEqual(len(out.splitlines()), 1, age)
            self.assertIn("has no min-release-age", out)

    def test_silent_when_fine_absent_or_unreadable(self):
        self.assertEqual(self.run_with('[ "$1" = --version ] && echo 11.21.3 || echo 3\n'), "")
        self.assertEqual(self.run_with('[ "$1" = --version ] && echo 11.10.0 || echo 0.5\n'), "")
        self.assertEqual(self.run_with(None), "")                       # no npm: nothing to say
        self.assertEqual(self.run_with("exit 1\n"), "")                  # npm that fails: not this check's business
        self.assertEqual(self.run_with("echo garbage\n"), "")

    def test_hook_entry(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            [group] = json.load(f)["hooks"]["SessionStart"]
        [h] = group["hooks"]
        self.assertEqual(h["command"], 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/npm_age.py"')
        self.assertEqual(h["onFailure"], "continue")    # never blocks a session
        with open(self.SCRIPT, encoding="utf-8") as f:
            src = f.read()
        imports = {line.split()[1].split(".")[0] for line in src.splitlines() if line.startswith(("import ", "from "))}
        self.assertEqual(imports - set(sys.stdlib_module_names), set())


if __name__ == "__main__":
    unittest.main()
