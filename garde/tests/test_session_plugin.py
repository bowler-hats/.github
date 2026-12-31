"""Tests of the session guards of the `garde` plugin (garde/hooks/): their handlers, what they refuse and what they let
pass, the plugin's manifest and its subagents.

Run: python3 -m unittest discover -s garde/tests -p 'test_session_plugin.py' -v   (standard library only).
"""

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
        self.assertEqual(set(hooks), {"PreToolUse"})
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
                # a closed brief carries every rule; a reviewer needs the project's own
                self.assertEqual("omitClaudeMd: true\n" in front, name == "mecanique")

    def test_standard_library_only(self):
        for path in (MODEL_HOOK, PackageAge.SCRIPT):
            with open(path, encoding="utf-8") as f:
                src = f.read()
            imports = {x.split()[1].split(".")[0] for x in src.splitlines() if x.startswith(("import ", "from "))}
            self.assertEqual(imports - set(sys.stdlib_module_names), set())


FAKE_NPM = """#!%s
import os, sys
args, env = sys.argv[1:], os.environ
if args[:1] == ["--version"]:
    print(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "version")).read())
    sys.exit()
given = dict(a[2:].split("=", 1) for a in args if a.startswith("--") and "=" in a)
before = given.get("before") or env.get("NPM_CONFIG_BEFORE")
if before:
    import datetime
    before = datetime.datetime.strptime(before[:10], "%%Y-%%m-%%d").strftime("%%a %%b %%d %%Y 00:00:00 GMT+0000 (UTC)")
print("before=%%s" %% (before or "null"))
print("min-release-age=%%s" %% (given.get("min-release-age") or env.get("NPM_CONFIG_MIN_RELEASE_AGE") or "null"))
""" % sys.executable


class PackageAge(unittest.TestCase):
    """The check before a command (hooks/package_age.py): no install that could bring a package younger than the delay."""
    SCRIPT = os.path.join(PLUGIN, "hooks", "package_age.py")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        for version in ("10.9.9", "11.21.3"):
            folder = os.path.join(self.dir, version)
            os.makedirs(folder)
            for name, text in (("npm", FAKE_NPM), ("npx", FAKE_NPM), ("version", version), ("tsc-global", "")):
                with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                    f.write(text)
                os.chmod(os.path.join(folder, name), 0o755)
        self.work = os.path.join(self.dir, "work", "sub")
        os.makedirs(os.path.join(self.dir, "work", "node_modules", ".bin"))
        os.makedirs(self.work)
        os.makedirs(os.path.join(self.dir, "work", "web", "node_modules", ".bin"))
        for tool in ("node_modules/.bin/tsc", "web/node_modules/.bin/local"):
            with open(os.path.join(self.dir, "work", tool), "w", encoding="utf-8"):
                pass

    def reason(self, command, npm="10.9.9", env=None, cwd=None):
        path = os.path.join(self.dir, npm) + os.pathsep + os.defpath if npm else os.path.join(self.dir, "none")
        e = {"PATH": path, "HOME": self.dir, "NPM_CONFIG_MIN_RELEASE_AGE": "3", **(env or {})}
        event = {"tool_name": "Bash", "cwd": cwd or self.work, "tool_input": {"command": command}}
        p = subprocess.run([sys.executable, "-I", self.SCRIPT], input=json.dumps(event), capture_output=True, text=True,
                           env=e, timeout=60)
        self.assertEqual((p.returncode, p.stderr), (0, ""), command)
        if not p.stdout:
            return None
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        return out["permissionDecisionReason"]

    def check(self, commands, refused, **kw):
        for c in commands:
            with self.subTest(command=c, **kw):
                (self.assertIsNotNone if refused else self.assertIsNone)(self.reason(c, **kw))

    def test_an_old_npm_is_refused_wherever_it_chooses_versions(self):
        self.check(["npm install", "npm i left-pad", "npm --prefix web add x", "npm update", "npm audit fix", "npm create vite",
                    "npm init vite@latest", "npm exec cowsay", "npm x -y cowsay@1", "npx cowsay", "npx -p a -- b",
                    "npx tsc@6", "cd /tmp && npm i x", "mkdir new && cd new && npm i x", "bash -c 'npm i x'",
                    "echo $(npm i x)", "bash <<'E'\nnpm i x\nE", "timeout 60 npm i x", "sudo npm i -g x",
                    "npx -w web local", "nvm --version; npm i x", "npm --fund false i x",
                    "NPM_CONFIG_BEFORE=2020-01-01; npm i x"], True)     # a variable the shell does not pass on

    def test_an_old_npm_passes_with_a_date_or_nothing_to_choose(self):
        self.check(["npm ci", "npm ci --ignore-scripts && npx vite build", "npm run install", "npm test", "npm view x",
                    "npm config get before", "npm link", "npm init -y", "npm audit", "npx tsc --noEmit", "npx tsc-global",
                    "npx --no cowsay", "npx --version", "npm i --dry-run x", "npx ./tool", "npm exec -c 'tsc'",
                    "NPM_CONFIG_BEFORE=2020-01-01 npm i x", "env NPM_CONFIG_BEFORE=2020-01-01 npx cowsay",
                    "export NPM_CONFIG_BEFORE=2020-01-01 && npm i x", "npm i x --before 2020-01-01",
                    "npx --before=2020-01-01 cowsay", "npm i x --before=$(date +%F)", "D=2020-01-01; npm i --before=$D x",
                    "echo npm install x", "git commit -m 'npm install x'", "grep 'npm i' README.md",
                    "nvm use 24 && npm i x", "npx --prefix ../web local", "npm exec --prefix=../web -- local",
                    "cat > a.sh <<'E'\nnpm i x\nE", "npm i 'x"], False)

    def test_an_option_after_the_name_belongs_to_what_npx_runs(self):
        self.check(["npx cowsay --before=2020-01-01", "npx cowsay --version"], True)

    def test_a_new_npm_passes_unless_the_delay_is_lowered(self):
        self.check(["npm i x", "npx cowsay", "npm i x --min-release-age=7", "npm i x --min-release-age-exclude=x"], False,
                   npm="11.21.3")
        self.check(["npm i x --min-release-age=0", "npm i x --min-release-age 1", "NPM_CONFIG_MIN_RELEASE_AGE=0 npm i x",
                    "env NPM_CONFIG_MIN_RELEASE_AGE=0 npm i x", "export NPM_CONFIG_MIN_RELEASE_AGE=0; npx cowsay",
                    "npm i x --before=2999-01-01", "npm i x --min-release-age-exclude='*'",
                    "NPM_CONFIG_BEFORE=2020-01-01 npm i x --min-release-age=0",
                    "NPM_CONFIG_MIN_RELEASE_AGE_EXCLUDE='*' npm i x"], True, npm="11.21.3")
        self.check(["npm i x"], True, npm="11.21.3", env={"NPM_CONFIG_MIN_RELEASE_AGE": "0"})
        self.check(["NPM_CONFIG_MIN_RELEASE_AGE=3 npm i x"], False, npm="11.21.3", env={"NPM_CONFIG_MIN_RELEASE_AGE": "0"})

    def test_the_npm_of_the_line_is_the_one_read(self):
        new = os.path.join(self.dir, "11.21.3")
        self.check(["PATH=%s:$PATH npm i x" % new, "env PATH=%s:$PATH npm i x" % new, "%s/npm i x" % new,
                    "export PATH=%s:$PATH; npx cowsay" % new], False)
        self.check(["%s/10.9.9/npm i x" % self.dir], True, npm="11.21.3")
        self.check(["npm i x"], False, npm=None)                     # no npm: nothing to install with

    def test_the_message_is_a_command_that_passes(self):
        why = self.reason("npm i x")
        self.assertIn("npm 10.9 ignores min-release-age", why)
        fix = re.search(r"NPM_CONFIG_BEFORE=\d{4}-\d\d-\d\d", why)[0]
        for npm in ("10.9.9", "11.21.3"):
            self.assertIsNone(self.reason(fix + " npm i x", npm=npm))
        self.assertIsNone(self.reason(fix + " npm i x", npm="11.21.3", env={"NPM_CONFIG_MIN_RELEASE_AGE": "0"}))
        self.assertNotIn("npm ci", why)
        with open(os.path.join(self.work, "package-lock.json"), "w", encoding="utf-8"):
            pass
        self.assertIn("run `npm ci`", self.reason("npm install"))

    @unittest.skipUnless(shutil.which("npm"), "no npm here")
    def test_the_real_npm_answers_as_expected(self):
        env = {"PATH": os.environ["PATH"]}
        self.check(["NPM_CONFIG_BEFORE=2020-01-01 npm i x", "npm i x --before=2020-01-01"], False, env=env)
        self.check(["npm i x --before=2999-01-01", "NPM_CONFIG_BEFORE=2999-01-01 npm i x"], True, env=env)

    def test_python_packages_named_without_a_date(self):
        self.check(["pip install six", "pip3 install -q --user six", "python3 -m pip install -U pip",
                    "python3 -I -m pip install six", "pip install -v six", 'pip install "six==$V"',
                    "uvx -v ruff", "uv add --no-binary six", "pipx install -f six", "pipx install --cooldown 1 six", "PIPX_COOLDOWN=3 pipx install six",
                    "uv run --script --with six a.py", "uv run -w six a.py",
                    "pip download six",
                    "pip install -r r.txt six", "PIP_UPLOADED_PRIOR_TO=P9D pip install six",       # ignored before pip 26
                    "pipx install six", "uv pip install six", "uv add six", "uv tool install six", "uvx six",
                    "uvx --from six cmd", "uv run --with six,x a.py", "uv add --exclude-newer '1 day' six",
                    "uvx --exclude-newer 2999-01-01 six"], True)
        self.check(["pip install -r r.txt", "pip install --require-hashes -r r.txt", "pip install -e .", "pip install ./a.whl",
                    "pip install --no-index six", "pip list",
                    "pip install --upgrade-strategy eager -r r.txt", "uv pip install --link-mode copy -r r.txt",
                    "pip install src/pkg", "pipx install --cooldown 3 six",
                    'pip install "$PWD[dev]"', "pip install $(ls dist/*.whl)",
                    "pip install --uploaded-prior-to=P3D six", "uv sync", "uv run a.py",
                    "uv run pip --version", "uvx --exclude-newer '3 days' six", "uvx --exclude-newer 2020-01-01 six",
                    "UV_EXCLUDE_NEWER='1 week' uvx six", "uv pip compile r.in", "uvx --exclude-newer $D six"], False)
        with open(os.path.join(self.dir, "work", "pyproject.toml"), "w", encoding="utf-8") as f:
            f.write('[tool.uv]\nexclude-newer = "3 days"\n')
        self.check(["uv add six"], False)
        self.check(["uvx six", "uv tool install six"], True)         # a tool does not read the project's setting

    def test_each_python_tool_has_its_own_remedy(self):
        for command, want in (("uv add six", "[tool.uv]"), ("uvx six", "right after `uvx`"), ("pipx run six", "use `uvx"),
                              ("uv pip install six", "right after `uv pip install`"), ("pip install six", "--system")):
            self.assertIn(want, self.reason(command), command)
        run = "uv run --with six a.py"
        self.assertIn("right after `uv run`", self.reason(run))
        with open(os.path.join(self.dir, "work", "pyproject.toml"), "w", encoding="utf-8"):
            pass
        self.assertIn("[tool.uv]", self.reason(run))                # a project: the option would make its lockfile stale

    def test_what_the_hook_cannot_read_passes(self):
        for text in ("{}", '{"tool_input": {"command": "ls"}}', '{"tool_input": {"command": 1}}', '{"tool_input": null}'):
            p = subprocess.run([sys.executable, "-I", self.SCRIPT], input=text, capture_output=True, text=True, timeout=30)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""), text)

    def test_hook_entry(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            [group] = [g for g in json.load(f)["hooks"]["PreToolUse"] if "package_age" in json.dumps(g)]
        self.assertEqual(group["matcher"], "^(Bash|Monitor|PowerShell)$")
        [h] = group["hooks"]
        self.assertEqual(h["command"], 'python3 -I "${CLAUDE_PLUGIN_ROOT}/hooks/package_age.py"')
        self.assertNotIn("async", h)
        self.assertEqual(h["onFailure"], "continue")


if __name__ == "__main__":
    unittest.main()
