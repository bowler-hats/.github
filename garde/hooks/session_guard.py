#!/usr/bin/env python3
"""Session guards of the organization, in observation: before each subagent start (Agent or Task tool), write one
line per control to a local journal. Never blocks, never speaks: stdout and stderr stay empty and the exit code is
always 0 (the hook is asynchronous, so nothing it could print would reach the model anyway). Standard library only.

Controls (their ids are shared with the owner's rules and journals, so they stay as they are):
- `delegation`: the subagent's model is named (by the call, or by the agent's own definition) and is not Fable.
- `appel-sous-agent`: its effort is named (by the call or by the definition), and its prompt carries the ban on
  further subagents and on the advisor.

A type whose definition fixes its model (`model:` other than `inherit` in its frontmatter) counts as named; the
definition is looked up in the project's and the user's `agents/` folders, and for `plugin:name` in the plugins'
folders. `fork` runs on its parent's model and effort by design: both count as named.

Journal: `$SESSION_GUARDS_JOURNAL`, else `${XDG_STATE_HOME:-~/.local/state}/bowler-hats/session-guards.tsv`.
Seven tab-separated columns: UTC date, `observation`, `hook <control>`, `0` (seen, fine) or `1` (fault) or `skip`,
empty, `session <first 8 characters of its id> ; <reason>`, project folder.

Test: `python3 session_guard.py --judge < event.json` prints the lines instead of writing them.
"""

import datetime
import json
import os
import re
import stat
import subprocess
import sys

FIXED = ("fork",)                       # built-in types that run on their parent's model and effort by design
BAN_SUBAGENT = re.compile(r"(?i)(?:aucun sous-agent|sans sous-agent|ni sous-agent|no sub-?agent)")
BAN_ADVISOR = re.compile(r"(?i)advisor")
FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.S)
MAX_DEPTH = 8                           # how deep the plugins' folders are walked for an agent's definition
MAX_FILES = 20000                       # and how many entries at most, so that the hook stays fast


def home():
    return os.path.expanduser("~")


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home(), ".claude")


def git_root(d):
    try:
        out = subprocess.run(["git", "-C", d, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=5)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def project_of(cwd):
    root = git_root(cwd) if cwd and os.path.isdir(cwd) else None
    return root or cwd or os.getcwd()


def frontmatter(path):
    """The `key: value` pairs of a Markdown file's frontmatter (top-level scalars only)."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):   # a link to a pipe or a device would hang the reader
            return None
        with open(path, encoding="utf-8") as f:
            text = f.read(65536)
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    m = FRONT.match(text)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        k = re.match(r"^([A-Za-z_][\w-]*):\s*(.*?)\s*$", line)
        if k:
            out[k.group(1)] = k.group(2).strip("'\"")
    return out


def in_folder(folder, name):
    """The definition named `name` in an `agents/` folder: by its frontmatter `name`, or by its file name."""
    if not os.path.isdir(folder):
        return None
    try:
        files = sorted(f for f in os.listdir(folder) if f.endswith(".md"))
    except OSError:
        return None
    for f in files:
        fm = frontmatter(os.path.join(folder, f))
        if fm is not None and (fm.get("name") == name or (not fm.get("name") and f[:-3] == name)):
            return fm
    return None


def plugin_names(folder):
    """The names a plugin's root folder answers to: the `name` of its manifest when it has one (some installs name the
    folder by an id), else the folder's name and its parent's (the cache keeps `<plugin>/<version>/`)."""
    try:
        with open(os.path.join(folder, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            name = json.load(f).get("name")
        if isinstance(name, str) and name:
            return {name}
    except (OSError, ValueError, AttributeError):
        pass
    return {os.path.basename(folder), os.path.basename(os.path.dirname(folder))}


def in_plugins(plugin, name):
    """The definition of `plugin:name`: an `agents/` folder at the root of a plugin of that name, in the plugins'
    folders of the configuration. The most recently changed one wins when several copies are installed."""
    base = os.path.join(config_dir(), "plugins")
    try:
        tops = sorted(os.listdir(base), key=lambda x: (x not in ("cache", "synced"), x))
    except OSError:
        tops = []
    found, seen = [], 0
    # installed copies first (cache/, synced/); marketplaces/ holds the sources of plugins that may not be installed
    for root in [os.path.join(base, t) for t in tops if t != "marketplaces" and os.path.isdir(os.path.join(base, t))]:
        for d, dirs, files in os.walk(root):
            seen += len(dirs) + len(files)
            if seen > MAX_FILES:
                dirs[:] = []
                break
            if d[len(root):].count(os.sep) >= MAX_DEPTH:
                dirs[:] = []
            dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x != "node_modules")
            if os.path.basename(d) != "agents" or plugin not in plugin_names(os.path.dirname(d)):
                continue
            fm = in_folder(d, name)
            if fm is not None:
                try:
                    found.append((os.path.getmtime(d), fm))
                except OSError:
                    found.append((0, fm))
    return max(found, key=lambda x: x[0])[1] if found else None


def definition(typ, cwd):
    """The frontmatter of the agent type's definition, or None when none is found (a built-in type, say)."""
    if ":" in typ:
        plugin, name = typ.split(":", 1)
        # this plugin's own agents first, read from the copy that runs this script: found wherever the session
        # loaded the plugin from (an install, a synced copy, `--plugin-dir`)
        own = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if plugin in plugin_names(own):
            fm = in_folder(os.path.join(own, "agents"), name)
            if fm is not None:
                return fm
        return in_plugins(plugin, name)
    for folder in project_folders(cwd) + [os.path.join(config_dir(), "agents")]:
        fm = in_folder(folder, typ)
        if fm is not None:
            return fm
    return None


def project_folders(cwd):
    """The `.claude/agents/` folders of the session's folder and of each parent up to its git root, nearest first."""
    if not cwd or not os.path.isdir(cwd):
        return []
    here = os.path.realpath(cwd)
    top = os.path.realpath(git_root(here) or here)
    out = []
    while True:
        out.append(os.path.join(here, ".claude", "agents"))
        if here == top or os.path.dirname(here) == here or not here.startswith(top + os.sep):
            break
        here = os.path.dirname(here)
    return out


def judge(ev):
    """The journal lines for one event: a list of (control, value, reason)."""
    if ev.get("hook_event_name") != "PreToolUse" or ev.get("tool_name") not in ("Agent", "Task"):
        return []
    inp = ev.get("tool_input") or {}
    if not isinstance(inp, dict):
        raise ValueError("tool_input is not an object")
    typ = str(inp.get("subagent_type") or "general-purpose")
    fixed = typ in FIXED
    cwd = ev.get("cwd")
    fm = None if fixed else definition(typ, cwd if isinstance(cwd, str) else "")
    fm = fm or {}
    model = str(inp.get("model") or "").lower()
    by_def = ""
    if not model:
        dm = (fm.get("model") or "").strip().lower()
        if dm and dm != "inherit":
            model, by_def = dm, ", model from its definition"
    effort = "effort" in inp or bool(fm.get("effort"))
    out = []
    if "fable" in model:
        out.append(("delegation", "1", "type %s, model Fable%s" % (typ, by_def)))
    elif not model and not fixed:
        out.append(("delegation", "1", "type %s, model not named" % typ))
    else:
        out.append(("delegation", "0", "type %s%s" % (typ, by_def)))
    miss = []
    if not effort and not fixed:
        miss.append("effort not named")
    prompt = str(inp.get("prompt") or "")
    if typ != "fork" and not (BAN_SUBAGENT.search(prompt) and BAN_ADVISOR.search(prompt)):
        miss.append("no ban on subagents and the advisor in the prompt")
    out.append(("appel-sous-agent", "1" if miss else "0", ", ".join(["type " + typ] + miss)))
    return out


def clean(s):
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(s)).split())


def journal_path():
    p = os.environ.get("SESSION_GUARDS_JOURNAL")
    if p:
        return p
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(home(), ".local", "state")
    return os.path.join(state, "bowler-hats", "session-guards.tsv")


def write(journal, ev, lines):
    if not lines:
        return
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sess = str(ev.get("session_id") or "?")[:8]
    cwd = ev.get("cwd")
    proj = project_of(cwd if isinstance(cwd, str) else "")
    text = "".join("%s\tobservation\thook %s\t%s\t\t%s\t%s\n" % (now, clean(c), v, clean("session %s ; %s" % (sess, r)),
                                                                   clean(proj)) for c, v, r in lines)
    os.makedirs(os.path.dirname(journal) or ".", exist_ok=True)
    fd = os.open(journal, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, text.encode("utf-8"))
    finally:
        os.close(fd)


def main(argv):
    test = len(argv) > 1 and argv[1] == "--judge"
    ev = {}
    try:
        ev = json.loads(sys.stdin.read() or "{}")
        if not isinstance(ev, dict):
            raise ValueError("the event is not an object")
        lines = judge(ev)
    except Exception as x:                       # never block, never speak: the failure is a journal line
        lines = [("observation", "skip", "failure " + type(x).__name__)]
        if not isinstance(ev, dict):
            ev = {}
    if test:
        for c, v, r in lines:
            print("%s\t%s\t%s" % (c, v, clean(r)))
        return 0
    try:
        write(journal_path(), ev, lines)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
