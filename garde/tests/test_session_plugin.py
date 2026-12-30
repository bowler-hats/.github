"""Tests of the session guards of the `garde` plugin (garde/hooks/): their handlers, what they refuse and what they let
pass, the plugin's manifest and its subagents.

Run: python3 -m unittest discover -s garde/tests -p 'test_session_plugin.py' -v   (standard library only).
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PLUGIN = os.path.join(ROOT, "garde")
MODEL_HOOK = os.path.join(PLUGIN, "hooks", "subagent_model.py")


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
