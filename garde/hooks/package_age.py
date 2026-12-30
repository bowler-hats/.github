#!/usr/bin/env python3
"""Session guard before a command: refuses one that would install packages younger than the organization's delay (three
days), and says what to write instead.

npm: the npm the line runs is asked for its own settings (`npm config get before min-release-age`), in the command's
folder, with the line's variables and options, so that nothing of npm's reading is imitated here. npm before 11.10.0
ignores `min-release-age` without a word but keeps to `before`. Only the subcommands that choose versions count (not
`npm ci`, which installs what the lockfile holds), and `npx` or `npm exec` only when the command is not there already.
pip, pipx and uv: a package named on the line, with no date of its own.

It guards against a session's mistakes: a session can switch hooks off, and G10 is the barrier for what a pull request
brings. Not read: an install started by a script, a package.json script or a Dockerfile; an npm changed on the same line
(`nvm use`) or its settings (`npm config set`, a written .npmrc); a date the line works out; `uv lock --upgrade` and the
other upgrades that name no package; pnpm, yarn and bun (no use here). What cannot be read passes (`onFailure: continue`).
Standard library only. The shell line is read by garde_hook.py.
"""

import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

DAYS = 3
NPM_READS_AGE = (11, 10)
NAMED = re.compile(r"(?<![\w-])(?:npm|npx|pip[\d.]*|pipx|uvx?)(?![\w-])")
INSTALL = {"install", "i", "in", "ins", "inst", "insta", "instal", "isnt", "isnta", "isntal", "isntall", "add",
           "install-test", "it", "update", "up", "upgrade", "udpate", "dedupe", "ddp"}
EXEC = {"exec", "x"}
WITH_NAME = {"link", "ln", "init", "create", "innit"}              # they fetch only when they name a package
NPM_VALUE = {"--prefix", "-C", "--before", "--min-release-age", "--min-release-age-exclude", "--userconfig",
             "--globalconfig", "--registry", "--workspace", "-w", "--loglevel", "--cache", "--tag", "--omit", "--include",
             "--package", "-p", "--call", "-c"}
NPM_SETTINGS = {"--prefix", "-C", "--before", "--min-release-age", "--userconfig", "--globalconfig"}
NOTHING_FETCHED = {"--no", "--no-install", "--offline", "--dry-run", "--help", "-h", "--version", "--no-index",
                   "--require-hashes", "-V"}
PIP_VALUE = {"-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-i", "--index-url", "--extra-index-url",
             "-t", "--target", "--prefix", "--root", "-f", "--find-links", "--python-version", "--platform", "--abi",
             "--implementation", "--only-binary", "--no-binary", "--progress-bar", "--src", "--log", "--proxy", "--cert",
             "--timeout", "--retries", "--cache-dir", "--uploaded-prior-to", "--exclude-newer", "--python", "-p",
             "-C", "--config-settings", "--report", "-d", "--dest", "-w", "--wheel-dir", "--group", "--extra",
             "--index", "--default-index", "--from", "--with", "--with-requirements", "--directory", "--project",
             "--package", "--trusted-host", "--with-editable", "--env-file", "--index-strategy", "--prerelease",
             "--upgrade-strategy", "--exists-action", "--use-feature", "--use-deprecated", "--root-user-action",
             "--client-cert", "--keyring-provider", "--link-mode", "--torch-backend", "--resolution", "--fork-strategy",
             "-P", "--upgrade-package", "--refresh-package", "--reinstall-package", "--exclude-newer-package",
             "--no-build-package", "--no-binary-package", "--no-sources-package", "--python-platform", "-b",
             "--build-constraints", "--build-constraint", "--constraints", "--overrides", "--override", "--excludes",
             "--requirements", "--config-file", "--allow-insecure-host", "--color", "--optional", "--script", "--branch",
             "--tag", "--rev", "--marker", "-m", "--module", "--bounds", "--no-extra", "--no-group", "--only-group",
             "--pip-args", "--suffix", "--backend", "--preinstall", "--config-setting", "--upgrade-group", "--only-final",
             "--all-releases", "--no-build-isolation-package", "--resume-retries", "--spec", "--app", "--python-args",
             "--cooldown"}


def reader():
    """garde_hook.py, for its reading of a shell line (an isolated Python does not look for modules beside a script)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "garde_hook.py")
    spec = importlib.util.spec_from_file_location("garde_hook", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def limit_day():
    return (now() - datetime.timedelta(days=DAYS)).strftime("%Y-%m-%d")


def expand(value, env):
    """A word with the line's variables put in; None when a part of it cannot be told."""
    def one(m):
        found = env.get(m[1] or m[2])
        if found is None:
            raise KeyError
        return found
    try:
        value = re.sub(r"\$(?:\{(\w+)\}|(\w+))", one, value)
    except KeyError:
        return None
    return None if "$" in value or "`" in value else value


def options(words, with_value, stop_at_name):
    """(option, value or None) pairs and the other words, up to `--`; with `stop_at_name`, up to the first other word,
    which is kept with those after it."""
    opts, names, i = [], [], 0
    while i < len(words):
        w = words[i]
        if w == "--":
            names += words[i + 1:]
            break
        if w.startswith("-") and len(w) > 1:
            key, eq, value = w.partition("=")
            if not eq and i + 1 < len(words) and (key in with_value or words[i + 1] in ("true", "false")):
                value, i = words[i + 1], i + 1
            opts.append((key, value if eq or value else None))
        elif stop_at_name:
            names += words[i:]
            break
        else:
            names.append(w)
        i += 1
    return opts, names


def parents(folder):
    """A folder and those above it."""
    folder = os.path.abspath(folder)
    while True:
        yield folder
        if os.path.dirname(folder) == folder:
            return
        folder = os.path.dirname(folder)


# ---------------------------------------------------------------- npm

def run(npm, args, folder, env):
    try:
        p = subprocess.run([npm, *args, "--logs-max=0"], capture_output=True, text=True, timeout=5,
                           stdin=subprocess.DEVNULL, cwd=folder, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def js_date(text):
    """The date npm prints (`Sun Dec 27 2026 00:00:00 GMT+0000 (...)`), or None."""
    m = re.match(r"\w{3} (\w{3} \d\d \d{4} \d\d:\d\d:\d\d) GMT([+-]\d{4})", text)
    return datetime.datetime.strptime(" ".join(m.groups()), "%b %d %Y %H:%M:%S %z") if m else None


def present(names, opts, folder, npm):
    """Whether what `npx` or `npm exec` runs is there already: nothing is fetched."""
    packages = [v for k, v in opts if k in ("--package", "-p")]
    if not packages and (not names or any(k in ("--call", "-c") for k, _ in opts)):
        return True
    root = next((os.path.join(folder, v) for k, v in opts if k in ("--prefix", "-C") and v), folder)
    for w in packages or names[:1]:
        if w.startswith((".", "/")):
            continue
        if not re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]+", w):
            return False                                            # a version, a range, an address: npm looks it up
        inside = os.path.join("node_modules", w) if packages or "/" in w else os.path.join("node_modules", ".bin", w)
        found = any(os.path.exists(os.path.join(d, inside)) for d in parents(root))
        if not found and (packages or not os.path.exists(os.path.join(os.path.dirname(npm), w))):
            return False
    return True


def npm_reason(words, folder, env, state):
    npx = os.path.basename(words[0]) == "npx"
    opts, names = options(words[1:], NPM_VALUE, npx)
    sub = "exec" if npx else names[0] if names else ""
    names = names if npx else names[1:]
    if sub in ("ci", "clean-install", "ic", "install-clean", "isntall-clean") or sub in INSTALL:
        state["installed"] = True                                   # the commands after it find its packages
    if not (sub in INSTALL or sub in EXEC or sub in WITH_NAME and names or sub == "audit" and names[:1] == ["fix"]) \
            or any(k in NOTHING_FETCHED or k == "-v" for k, _ in opts):         # -v: verbose for pip, pipx and uv
        return None
    tool = shutil.which(words[0], path=env.get("PATH")) if "/" not in words[0] else os.path.join(folder, words[0])
    npm = os.path.join(os.path.dirname(tool), "npm") if tool else ""
    if not os.access(npm, os.X_OK):
        return None
    if sub in EXEC and (state.get("installed") or present(names, opts, folder, npm)):
        return None
    args = []
    for k, v in opts:
        if k in NPM_SETTINGS and v is not None:
            v = expand(v, env)
            if v is None:
                return None                                         # a value worked out by the line: it cannot be told
            args.append(("--prefix" if k == "-C" else k) + "=" + v)
        elif k in ("-g", "--global"):
            args.append("--global")
    version = re.match(r"(\d+)\.(\d+)", run(npm, ["--version"], folder, env) or "")
    read = run(npm, args + ["config", "get", "before", "min-release-age"], folder, env)
    if not version or read is None:
        return None
    values = dict(line.split("=", 1) for line in read.splitlines() if "=" in line)
    reads_age = (int(version[1]), int(version[2])) >= NPM_READS_AGE
    before = js_date(values.get("before", ""))
    age = values.get("min-release-age", "")
    age = float(age) if re.fullmatch(r"\d+(\.\d+)?", age) else None
    exempt = [v for k, v in opts if k == "--min-release-age-exclude"] + \
        [v for k, v in env.items() if k.lower() == "npm_config_min_release_age_exclude"]
    if any(re.search(r"[*?!\[{]", v or "") for v in exempt):
        return "this line exempts packages from the delay by a pattern: name the one package the owner agreed to"
    if before is not None:
        # The nearer setting wins in npm (option, variable, .npmrc), and `before` over the age when both come from one.
        given = {k for k, _ in opts}
        nearer = "--before" in given or "--min-release-age" not in given and any(
            k.lower() == "npm_config_before" for k in env)
        held = before <= now() - datetime.timedelta(days=DAYS) and (
            nearer or not reads_age or age is None or age >= DAYS)
    else:
        held = reads_age and age is not None and age >= DAYS
    if held:
        return None
    if before is not None or reads_age:
        why = "the delay before a new version (%d days) is lowered or missing for this npm command" % DAYS
    else:
        why = "npm %s.%s ignores min-release-age (npm 11.10 reads it): this command could install packages published " \
              "today" % version.groups()
    lock = sub in INSTALL and not names and any(
        os.path.exists(os.path.join(folder, f)) for f in ("package-lock.json", "npm-shrinkwrap.json"))
    fix = "%swrite NPM_CONFIG_BEFORE=%s right before %s, with no other --before nor --min-release-age" % (
        "run `npm ci`, which installs what the lockfile holds; to change versions, " if lock else "", limit_day(),
        os.path.basename(words[0]))
    if reads_age:
        fix += " (a younger fix: with the owner's word, --min-release-age-exclude=<package>)"
    return why + ": " + fix


# ---------------------------------------------------------------- pip, pipx, uv

UNITS = {"h": 1 / 24, "d": 1, "w": 7, "m": 30, "y": 365}


def old_enough(value):
    """Whether a date or a duration given to pip or uv is at least the delay; True when it cannot be told."""
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", value)
    if m:
        return value[:10] <= limit_day()
    m = re.fullmatch(r"\s*P?T?(\d+)\s*([hdwmy])[a-z]*(?:\s+ago)?\s*", value, re.I)
    return not m or int(m[1]) * UNITS[m[2].lower()] >= DAYS


def uv_project_date(folder):
    """The exclude-newer of the project (none for a tool, which does not read it) or of the user's uv.toml, or None."""
    files = [os.path.join(d, f) for d in (parents(folder) if folder else ()) for f in ("uv.toml", "pyproject.toml")]
    for path in files + [os.path.expanduser("~/.config/uv/uv.toml")]:
        try:
            with open(path, encoding="utf-8") as f:
                m = re.search(r"(?m)^\s*exclude-newer\s*=\s*[\"']([^\"']+)", f.read())
        except (OSError, UnicodeDecodeError):
            continue
        if m:
            return m[1]
    return None


def from_registry(word):
    """A package a registry gives: not a folder, a file, an address, nor a path the line works out."""
    return not re.search(r"^[.~$]|[/`]|\.(?:whl|zip|tar\.\w+)$", word)


def python_reason(words, folder, env):
    tool = re.sub(r"[\d.]+$", "", os.path.basename(words[0]))
    if tool == "uvx":
        words = ["uv", "tool", "run"] + words[1:]
    uv = tool in ("uv", "uvx")
    names = options(words[1:], PIP_VALUE, False)[1]
    plain = {"-f", "-e"} if tool == "pipx" else {"--no-binary"} if uv and names[:1] != ["pip"] else set()
    if uv and names[:1] == ["run"]:
        plain |= {"--script", "-m", "--module"}
    with_value = PIP_VALUE - plain                                  # those that are flags for this tool
    opts, names = options(words[1:], with_value, False)
    if uv and names[:1] == ["pip"]:
        sub, named = "pip " + "".join(names[1:2]), names[2:]
        counts = names[1:2] == ["install"]
    elif uv and names[:1] == ["tool"]:
        sub, named = "tool " + "".join(names[1:2]), names[2:]
        counts = names[1:2] in (["install"], ["run"])
    else:
        sub, named = "".join(names[:1]), names[1:]
        counts = sub in (("add", "run") if uv else ("install", "run", "inject") if tool == "pipx" else
                         ("install", "download", "wheel"))
    if not counts:
        return None
    if sub in ("run", "tool run"):                                  # what follows the command's name is its own
        i = words.index("run") + 1
        opts, named = options(words[i:], with_value, True)
        named = [] if sub == "run" and uv or any(k in ("--from", "--spec") for k, _ in opts) else named[:1]
    named = named + [x for k, v in opts if (k in ("--from", "--with", "--spec") or uv and k == "-w") and v for x in v.split(",")]
    if not any(from_registry(w) for w in named) or any(k in NOTHING_FETCHED for k, _ in opts):
        return None
    given = [v for k, v in opts if k == ("--exclude-newer" if uv else "--uploaded-prior-to") and v]
    date = given[-1] if given else None
    if uv and not given:
        date = env.get("UV_EXCLUDE_NEWER") or uv_project_date(None if sub.startswith("tool") else folder)
    if tool == "pipx":          # its own delay, in days; the variable does not count: an older pipx ignores it silently
        date = next((v for k, v in opts if k == "--cooldown"), None)
        date = date + " days" if date else None
    if date is not None:
        date = expand(date, env)
        if date is None or old_enough(date):
            return None
    if uv and (sub == "add" or sub == "run" and any(os.path.exists(os.path.join(d, "pyproject.toml"))
                                                    for d in parents(folder))):
        # The option would leave a lockfile that uv calls stale.
        fix = "write exclude-newer = \"%d days\" under [tool.uv] in pyproject.toml, then run it again" % DAYS
    elif uv:
        fix = "add --exclude-newer \"%d days\" right after `%s`" % (DAYS, tool if tool == "uvx" else "uv " + sub)
    elif tool == "pipx":
        fix = ("use `uvx --exclude-newer \"%d days\" <package>`" if sub == "run" else
               "use `uv tool install --exclude-newer \"%d days\" <package>`") % DAYS
    else:
        fix = ("use `uv pip install --exclude-newer \"%d days\" <package>` (with --system outside a virtual environment), "
               "or pip 26 or later with --uploaded-prior-to=P%dD" % (DAYS, DAYS))
    return "this command could install a package published today (nothing here holds the delay of %d days): %s" % (
        DAYS, fix)


# ---------------------------------------------------------------- the line

def line_reason(hook, segs, folder, env, state, depth=0):
    """The first reason to refuse a line; `env` follows what the line sets."""
    folders = hook.Folders(folder)
    for seg in segs:
        folders.enter(seg)
        here = os.path.abspath(folders.here or folder)
        while not os.path.isdir(here):                              # a folder the line makes: the settings above it
            here = os.path.dirname(here)
        for sub in seg.subs:
            why = line_reason(hook, sub, here, dict(env), state, depth)
            if why:
                return why
        sets, words = hook.command(seg.words)
        if not words:
            env.update({k: expand(v, env) or v for k, v in sets.items() if k in env})
            continue
        if folders.move(seg, words):
            continue
        name = os.path.basename(words[0])
        if name in ("export", "declare", "typeset"):
            env.update({k: expand(v, env) or v for k, v in (w.split("=", 1) for w in words[1:] if "=" in w)})
            continue
        if name == "unset":
            for w in words[1:]:
                env.pop(w, None)
            continue
        if name in ("nvm", "fnm", "mise", "asdf") and words[1:2] and words[1] in ("use", "install", "shell", "exec"):
            state["npm unknown"] = True                             # the npm of the commands after it cannot be told
        kind, payload, _ = hook.unwrap(words)
        own = dict(env)
        before = words[:len(words) - len(payload)] if kind == "cmd" else words      # `env A=b npm`, `sudo A=b npm`
        for k, v in list(sets.items()) + [w.split("=", 1) for w in before if hook.ASSIGN.match(w)]:
            own[k] = expand(v, env) or v
        for i, w in enumerate(before[:-1]):
            if w in ("-u", "--unset") and name == "env":
                own.pop(before[i + 1], None)
        if kind in ("script", "stdin") and depth < 4:
            text = payload if kind == "script" else hook.stdin_text(seg, here)
            try:
                why = text and line_reason(hook, hook.parse(text), here, own, state, depth + 1)
            except ValueError:
                why = None
        elif kind == "cmd" and payload:
            why = command_reason(payload, here, own, state)
        else:
            why = None
        if why:
            return why
    return None


def command_reason(words, folder, env, state):
    name = os.path.basename(words[0])
    if re.fullmatch(r"python[\d.]*", name) and "-m" in words[:-1]:
        i = words.index("-m") + 1
        if words[i] in ("pip", "pipx", "uv") and all(w.startswith("-") for w in words[1:i]):
            words, name = words[i:], words[i]
    if name in ("npm", "npx"):
        dates = [v for k, v in env.items() if k.lower() in ("npm_config_before", "npm_config_min_release_age")]
        if state.get("npm unknown") or any("$" in v for v in dates):
            return None                                             # worked out by the line: it cannot be told
        return npm_reason(words, folder, env, state)
    if re.fullmatch(r"pip[\d.]*|pipx|uvx?", name):
        return python_reason(words, folder, env)
    return None


def main():
    event = json.load(sys.stdin)
    command = str((event.get("tool_input") or {}).get("command", ""))
    if not NAMED.search(command):
        return 0
    hook = reader()
    try:
        segs = hook.parse(command)
    except ValueError:
        return 0
    why = line_reason(hook, segs, event.get("cwd") or os.getcwd(), dict(os.environ), {})
    return hook.deny(why) if why else 0


if __name__ == "__main__":
    sys.exit(main())
