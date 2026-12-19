#!/usr/bin/env python3
"""PreToolUse hook of the `garde` plugin: the guard before the push, and no unsigned approval.

It guards against a session's mistakes and the instructions slipped to it that it would follow naively, not against a
session that sets out to evade it (a session can switch hooks off): the required guard on the pull request is the
barrier for pushes, the lock (`garde/approval.py`) for approvals. Two checks, on the tool call Claude Code passes on
stdin (JSON):

1. A push to a `bowler-hats` repository (`git push`, `git -C <dir> push`, `git-push`, a git alias that pushes,
   `tools/pret.sh`, a shell script it runs; also behind shell keywords, a wrapper such as `timeout`, `sudo`, `env`,
   `xargs`, `watch`, `bash -c`, `eval`, a substitution or a heredoc): the guard's analysis (`garde.py analyse`, no
   judge, no network unless the pinned tools are there) on each pushed commit against its merge base with the default
   branch of the repository read on the server; any block denies the call. Denied too: a push whose folder cannot be
   told, whose base cannot be read, whose commit cannot be resolved or has no common history with the base, or that
   moves the repository (`--git-dir`, `--work-tree`, `GIT_DIR=`, `submodule foreach`, `send-pack`), or that follows,
   on the same line, a change of the remotes or of git's configuration, nested commands, aliases and edits of a git
   config file included; `gh repo create --push`. A command the hook
   cannot read but that names a push (an unbalanced quote, an interpreter) has the current branch analysed. The
   repository is the one the push goes to: every push URL of the remote it names (or of every remote when that
   cannot be told), with the configuration given on the line. No tools: gitleaks, actionlint, zizmor and G10 run in
   the required guard on the pull request.
2. A command or a GitHub MCP tool call that holds `Owner-approval: <sha>` without the owner's signature after it: the
   lock would not count it, and a session never writes one (the owner signs on the approval page, or types the line
   himself on GitHub).

Exit 0 with nothing printed lets the call go on to the usual permission checks; a denial is a JSON
`permissionDecision: deny` with its reason. A crash or a timeout blocks the call too (`onFailure: block` in
hooks.json). Standard library only; the analysis runs garde.py with an interpreter that has PyYAML.
"""

import itertools
import json
import shlex
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the plugin's root: garde/ of bowler-hats/.github
ORG = "bowler-hats"
DEADLINE = time.monotonic() + 540            # the handler's timeout in hooks.json is 600 s: refuse cleanly before it
PUSH_WORD = re.compile(r"push|pret\.sh|send-pack", re.I)
# `git remote get-url [--push] [--all]` reads a URL: these words alone (after `git` or a variable naming it) are left out
# of the search for a push word; the remote's name and all that follows are still searched
READS_URL = re.compile(r"(?:(?<![\w./-])git|\$\{?\w+\}?)\s+remote\s+get-url(?:\s+--(?:push|all))*(?![\w-])", re.I)


def names_push(text):
    """Whether a text names a push, the read-only `remote get-url` left out."""
    return PUSH_WORD.search(READS_URL.sub(" ", text)) is not None
ORG_URL = re.compile(r"(?:^|[/:])%s/([\w.-]+?)(?:\.git)?/*$" % ORG, re.I)
UNKNOWN = "$(...)"                           # stands in a word for a substitution, whose value cannot be told
SHELL_TOOLS = ("Bash", "Monitor", "PowerShell")


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": "garde: " + reason}}))
    return 0


def remaining():
    return DEADLINE - time.monotonic()


# ---------------------------------------------------------------- reading a shell line

GROUPS = itertools.count(1)


class Segment:
    """A simple command: its words (quotes removed, a substitution left as UNKNOWN), the bodies of its heredocs, the
    files it reads with `<`, and its substitutions, each parsed as a line of its own. Also: the words the shell
    expands (an unquoted `$`, `{`, `*`, `?` or `[`, or a `$` between double quotes), which of its heredocs expand (an
    unquoted delimiter), the subshells `( )` it sits in, and whether it runs apart (a pipeline, `&`): a `cd` there
    does not move the commands after it."""

    def __init__(self):
        self.words, self.heredocs, self.inputs, self.outputs, self.subs = [], [], [], [], []
        self.expands, self.open_heredocs, self.group, self.apart, self.defines = set(), [], (), False, None

    def text(self):
        return " ".join(self.words) + "\n" + "\n".join(self.heredocs)


def parse(src):
    """The simple commands of a shell line; raises ValueError when it cannot be read (an unbalanced quote or
    substitution)."""
    return _parse(src, 0, None)[0]


def _parse(src, i, closing):
    segs, n = [], len(src)
    state = {"seg": Segment(), "word": None, "redirect": None, "quoted": False, "wild": False}
    pending, depth, groups = [], 0, []

    def end_word():
        w, r = state["word"], state["redirect"]
        quoted, wild = state["quoted"], state["wild"]
        state["quoted"] = state["wild"] = False
        if w is None:
            return
        if wild:
            state["seg"].expands.add(w)
        if r == "in":
            state["seg"].inputs.append(w)
        elif r == "out":
            state["seg"].outputs.append(w)
        elif r in ("heredoc", "heredoc-"):
            pending.append((w, r == "heredoc-", state["seg"], not quoted))
        elif r is None:
            state["seg"].words.append(w)
        state["word"], state["redirect"] = None, None

    def end_segment():
        end_word()
        s = state["seg"]
        if s.words or s.heredocs or s.subs or s.inputs or s.outputs or any(p[2] is s for p in pending):
            s.group = tuple(groups)
            segs.append(s)
        state["seg"] = Segment()

    def add(text):
        state["word"] = (state["word"] or "") + text

    def heredocs(i):
        for delim, strip, seg, expands in pending:
            body = []
            while i < n:
                j = src.find("\n", i)
                line, i = (src[i:j], j + 1) if j >= 0 else (src[i:], n)
                if (line.lstrip("\t") if strip else line) == delim:
                    break
                body.append(line)
            seg.heredocs.append("\n".join(body))
            seg.open_heredocs.append(expands)
        del pending[:]
        return i

    def substitution(i, close):
        sub, i = _parse(src, i, close)
        state["seg"].subs.append(sub)
        return i

    while i < n:
        c = src[i]
        if closing == "`" and c == "`":
            end_segment()
            return segs, i + 1
        if c == "\\":
            if src.startswith("\n", i + 1):
                i += 2
                continue
            state["quoted"] = True
            add(src[i + 1:i + 2])
            i += 2
            continue
        if c == "'":
            j = src.find("'", i + 1)
            if j < 0:
                raise ValueError("unbalanced quote")
            state["quoted"] = True
            add(src[i + 1:j])
            i = j + 1
            continue
        if c == '"':
            i += 1
            state["quoted"] = True
            add("")
            while True:
                if i >= n:
                    raise ValueError("unbalanced quote")
                c = src[i]
                if c == '"':
                    i += 1
                    break
                if c == "\\" and i + 1 < n and src[i + 1] in '"\\$`\n':
                    add("" if src[i + 1] == "\n" else src[i + 1])
                    i += 2
                elif src.startswith("$(", i):
                    i = substitution(i + 2, ")")
                    add(UNKNOWN)
                elif c == "`":
                    i = substitution(i + 1, "`")
                    add(UNKNOWN)
                else:
                    state["wild"] = state["wild"] or c == "$"
                    add(c)
                    i += 1
            continue
        if src.startswith("$(", i):
            i = substitution(i + 2, ")")
            add(UNKNOWN)
            continue
        if c == "`":
            i = substitution(i + 1, "`")
            add(UNKNOWN)
            continue
        if c in "<>" and src.startswith("(", i + 1):                   # process substitution, a file name
            i = substitution(i + 2, ")")
            add(UNKNOWN)
            continue
        if c == "#" and state["word"] is None:
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if c in " \t\r":
            end_word()
            i += 1
            continue
        if c == "\n":
            end_segment()
            i = heredocs(i + 1)
            continue
        if c == "&" and src.startswith("&>", i):
            end_word()
            i += 3 if src.startswith("&>>", i) else 2
            state["redirect"] = "out"
            continue
        if c in ";&|":
            op = src[i:i + 2] if src[i:i + 2] in ("&&", "||", ";;", "|&", ";&") else c
            if op in ("|", "|&", "&"):
                state["seg"].apart = True                               # a pipeline or a background job
            end_segment()
            state["seg"].apart = op in ("|", "|&")
            i += len(op)
            continue
        if c == "(":
            empty = re.match(r"\(\s*\)", src[i:])
            if empty and state["word"] is not None and state["redirect"] is None \
                    and state["seg"].words in ([], ["function"]):          # name() : a function, its body follows
                state["seg"].defines = state["word"]
                state["seg"].words = []
                state["word"], state["quoted"], state["wild"] = None, False, False
                i += empty.end()
                continue
            end_segment()
            depth += 1
            groups.append(next(GROUPS))
            i += 1
            continue
        if c == ")":
            end_segment()
            i += 1
            if closing == ")" and depth == 0:
                return segs, i
            depth = max(0, depth - 1)
            if groups:
                groups.pop()
            continue
        if c in "<>":
            if state["word"] is not None and state["word"].isdigit():
                state["word"] = None                                    # a file descriptor
            else:
                end_word()
            if src.startswith("<<<", i):
                i, state["redirect"] = i + 3, "string"
                continue
            if src.startswith("<<", i):
                i += 2
                state["redirect"] = "heredoc-" if src.startswith("-", i) else "heredoc"
                i += 1 if src.startswith("-", i) else 0
                continue
            i += 1
            if i < n and src[i] in ">|&":
                dup = src[i] == "&"
                i += 1
                m = re.match(r"\d+-?|-", src[i:]) if dup else None
                if m:
                    i += m.end()
                    continue
            state["redirect"] = "in" if c == "<" else "out"
            continue
        state["wild"] = state["wild"] or c in "$*?[{"
        add(c)
        i += 1
    if closing:
        raise ValueError("unbalanced substitution")
    end_segment()
    heredocs(n)
    return segs, n


KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "time", "coproc", "fi", "done",
            "esac", "function"}
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
# Variables that move the repository or git's configuration (a global configuration can rewrite a push URL).
GIT_ENV = re.compile(r"^(?:GIT_DIR|GIT_WORK_TREE|GIT_CONFIG\w*|GIT_EXEC_PATH|GIT_NAMESPACE|GIT_INDEX_FILE|HOME|"
                     r"XDG_CONFIG_HOME)=")
GIT_ENV_NAME = re.compile(r"^(?:GIT_DIR|GIT_WORK_TREE|GIT_CONFIG\w*|GIT_EXEC_PATH|GIT_NAMESPACE|GIT_INDEX_FILE|HOME|"
                          r"XDG_CONFIG_HOME)(?:=.*)?$", re.S)
# Builtins that set a variable from their arguments (`export GIT_DIR`, `read GIT_DIR`, `printf -v GIT_DIR`).
SETTERS = {"export", "read", "declare", "typeset", "local", "readonly", "printf", "mapfile", "readarray", "let"}
# What a sourced script or eval'd code does that moves the folder or the repository of the commands after it.
MOVES_AFTER = re.compile(r"\b(?:cd|pushd|popd)\b|\b(?:GIT_[A-Z_]+|HOME|XDG_CONFIG_HOME)\b")


def moves_repository(segs):
    """Whether a line sets a variable that moves the repository or git's configuration (GIT_DIR=, export GIT_DIR,
    read GIT_DIR)."""
    for s in all_segments(segs):
        if any(GIT_ENV.match(w) for w in s.words):
            return True
        _, words = command(s.words)
        if words and os.path.basename(words[0]) in SETTERS and any(GIT_ENV_NAME.match(w) for w in words[1:]):
            return True
    return False


class Folders:
    """The folder a line's commands run from, as `cd`, `pushd` and `popd` move it: a `cd` in a subshell `( )`
    moves only the commands of that subshell, and one in a pipeline or a background job moves none."""

    def __init__(self, here):
        self.here, self.prev, self.stack, self.open = here, here, [], []

    def enter(self, seg):
        while self.open and self.open[-1][0] not in seg.group:
            _, (self.here, self.prev, self.stack) = self.open.pop()
        for g in seg.group:
            if g not in [o[0] for o in self.open]:
                self.open.append((g, (self.here, self.prev, list(self.stack))))

    def move(self, seg, words):
        """True when `words` is cd, pushd or popd (then the folder has moved, unless the command runs apart)."""
        name = os.path.basename(words[0])
        if name not in ("cd", "pushd", "popd"):
            return False
        if seg.apart:
            return True
        args = [w for w in words[1:] if w == "-" or not w.startswith("-")]
        if name == "popd":
            self.prev, self.here = self.here, (self.stack.pop() if self.stack else None)
            return True
        target = args[0] if args else "~"
        new = self.prev if target == "-" else resolve(self.here, target)
        if name == "pushd":
            self.stack.append(self.here)
        self.prev, self.here = self.here, new
        return True


def command(words):
    """(assignments before it, words of the command) once the shell keywords and the assignments are dropped."""
    words, env = list(words), {}
    while words:
        if words[0] == "function" and len(words) > 1:                # function NAME [()] { body: the body's words
            words = words[2:]
            words = words[1:] if words[:1] == ["()"] else words
        elif words[0] in KEYWORDS:
            words.pop(0)
        elif ASSIGN.match(words[0]):
            k, v = words.pop(0).split("=", 1)
            env[k] = v
        else:
            break
    return env, words


def all_segments(segs):
    for s in segs:
        yield s
        for sub in s.subs:
            for x in all_segments(sub):
                yield x


SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "mksh", "fish"}
WRAPPERS = {"sudo", "doas", "nice", "nohup", "time", "exec", "command", "builtin", "stdbuf", "ionice", "chronic",
            "caffeinate", "setsid", "unbuffer", "chrt", "taskset", "systemd-run", "firejail", "unshare", "busybox"}
WRAPPER_ARG = {"-n", "-u", "-g", "-p", "-c", "-s", "-k", "-a", "-o", "-e", "-i", "-C", "-D", "-h", "-r", "-t",
               "--signal", "--kill-after", "--user", "--group", "--adjustment", "--class", "--classdata"}
FANOUT_ARG = {"-I", "-L", "-n", "-P", "-d", "-a", "-E", "-s", "-j", "--jobs", "-S", "--sshlogin", "--delimiter",
              "--max-args", "--max-procs", "--arg-file", "--replace"}


GH_GLOBAL_VALUE = {"-R", "--repo", "--hostname"}


def gh_order(words):
    """gh's words with the options written before the subcommand moved after it (`gh -R o/r pr comment 12` is
    `gh pr comment 12 -R o/r`)."""
    if not words or os.path.basename(words[0]) != "gh":
        return words
    front, i = [], 1
    while i < len(words) and words[i].startswith("-") and words[i] not in ("--help", "--version"):
        take = 2 if words[i] in GH_GLOBAL_VALUE else 1
        front += words[i:i + take]
        i += take
    if not front or i >= len(words):
        return words
    sub = [words[i]] + ([words[i + 1]] if i + 1 < len(words) and not words[i + 1].startswith("-") else [])
    return [words[0]] + sub + front + words[i + len(sub):]


def unwrap(words):
    """What a command runs: ("cmd", words, flags), ("script", text, flags) for a shell's -c, eval, watch, `script -c`,
    `su -c` or `env -S`, ("file", path, flags) for a shell or `source` given a file, ("stdin", None, flags) for a shell
    reading its input. Flags: "fanout" (xargs, parallel: arguments come from elsewhere), "chdir:<dir>" (env -C)."""
    flags = []
    while words:
        name, args = os.path.basename(words[0]), words[1:]
        if name in SHELLS:
            i, has_c = 0, False
            while i < len(args) and args[i][:1] in "-+" and args[i] not in ("-", "--"):
                if args[i] in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file"):
                    i += 2
                    continue
                if not args[i].startswith("--") and "c" in args[i][1:]:
                    has_c = True
                i += 1
            i += 1 if i < len(args) and args[i] == "--" else 0
            if has_c:
                return "script", (args[i] if i < len(args) else ""), flags
            return ("file", args[i], flags) if i < len(args) else ("stdin", None, flags)
        if name in ("source", "."):
            return ("file", args[0], flags) if args else ("cmd", [], flags)
        if name == "eval":
            return "script", " ".join(args), flags
        if name == "watch":
            i = 0
            while i < len(args) and args[i].startswith("-"):
                i += 2 if args[i] in ("-n", "--interval", "-q", "--equexit") else 1
            return "script", " ".join(args[i:]), flags
        if name in ("script", "su", "runuser"):
            for j, a in enumerate(args):
                if a.startswith("--command="):
                    return "script", a.split("=", 1)[1], flags
                short_c = a[:1] == "-" and not a.startswith("--") and "c" in a[1:]
                if (a == "--command" or short_c) and j + 1 < len(args):
                    return "script", args[j + 1], flags
            return "stdin", None, flags
        if name == "env":
            i = 0
            while i < len(args):
                a = args[i]
                if a in ("-C", "--chdir") and i + 1 < len(args):
                    flags.append("chdir:" + args[i + 1])
                    i += 2
                elif a.startswith("--chdir="):
                    flags.append("chdir:" + a.split("=", 1)[1])
                    i += 1
                elif a in ("-S", "--split-string") or a.startswith("--split-string="):
                    rest = ([a.split("=", 1)[1]] if "=" in a else []) + args[i + 1:]
                    return "script", " ".join(rest), flags
                elif a in ("-u", "--unset"):
                    i += 2
                elif a.startswith("-") or ASSIGN.match(a):
                    i += 1
                else:
                    break
            words = args[i:]
            continue
        if name in ("xargs", "parallel"):
            flags.append("fanout")
            i = 0
            while i < len(args) and args[i].startswith("-"):
                i += 2 if args[i] in FANOUT_ARG else 1
            rest = args[i:]
            words = rest[:rest.index(":::")] if ":::" in rest else rest
            continue
        if name == "flock":
            i = 0
            while i < len(args) and args[i].startswith("-"):
                if args[i] in ("-c", "--command") and i + 1 < len(args):
                    return "script", args[i + 1], flags
                i += 2 if args[i] in ("-w", "--timeout", "-E", "--conflict-exit-code") else 1
            rest = args[i + 1:]                                         # the lock file, then the command
            if rest[:1] in (["-c"], ["--command"]) and len(rest) > 1:
                return "script", rest[1], flags
            words = rest
            continue
        if name == "timeout":
            i = 0
            while i < len(args) and args[i].startswith("-"):
                i += 2 if args[i] in ("-s", "-k", "--signal", "--kill-after") else 1
            words = args[i + 1:]                                        # the duration, then the command
            continue
        if name in WRAPPERS:
            i = 0
            while i < len(args) and args[i].startswith("-"):
                i += 2 if args[i] in WRAPPER_ARG else 1
            words = args[i:]
            continue
        return "cmd", gh_order(words), flags
    return "cmd", [], flags


def resolve(here, path):
    """A folder or file named in a command, from `here`: None when it cannot be told (a variable left, a
    substitution, an unknown starting folder)."""
    if here is None or path is None:
        return None
    path = os.path.expanduser(path.replace("${PWD}", here).replace("$PWD", here))
    path = os.path.expandvars(path)
    if "$" in path or "`" in path:
        return None
    return os.path.normpath(os.path.join(here, path))


def read_script(here, path):
    """The text of a shell script a command runs, or None."""
    full = resolve(here, path)
    if full is None or not os.path.isfile(full):
        return None
    try:
        if os.path.getsize(full) > 512000:
            return None
        with open(full, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def is_shell_script(here, path):
    """A file a shell runs: named .sh or .bash, with a shell's #! line, or executable with no #! line at all (the shell
    runs it itself)."""
    full = resolve(here, path)
    if full is None or not os.path.isfile(full):
        return False
    if full.endswith((".sh", ".bash")):
        return True
    try:
        with open(full, "rb") as f:
            first = f.readline(200)
    except OSError:
        return False
    if not first.startswith(b"#!"):
        return os.access(full, os.X_OK) and b"\0" not in first
    return re.match(rb"#!.*\b(?:ba|z|da|k|mk)?sh\b", first) is not None


SYSTEM_DIRS = ("/usr/", "/bin/", "/sbin/", "/lib/", "/opt/", "/snap/", "/nix/", "/Applications/", "/Library/",
               "/System/")


def script_on_path(here, word):
    """The shell script a command runs: by its path, or found on PATH outside the system's folders; None if none."""
    if "/" in word:
        return word if is_shell_script(here, word) else None
    found = shutil.which(word)
    if found and not os.path.realpath(found).startswith(SYSTEM_DIRS) and is_shell_script(here, found):
        return found
    return None


def stdin_text(seg, here):
    """The script a shell reads on its standard input: its heredocs, or the file given with `<`; None from a pipe or a
    here-string, which cannot be read."""
    if seg.heredocs:
        return "\n".join(seg.heredocs)
    if seg.inputs:
        return read_script(here, seg.inputs[-1])
    return None


# ---------------------------------------------------------------- git

GIT_BUILTINS = {"add", "am", "apply", "bisect", "blame", "branch", "checkout", "cherry-pick", "clean", "clone", "commit",
                "config", "describe", "diff", "fetch", "format-patch", "gc", "grep", "init", "log", "ls-files",
                "ls-remote", "ls-tree", "merge", "merge-base", "mv", "notes", "pull", "push", "rebase", "reflog",
                "remote", "reset", "restore", "rev-list", "rev-parse", "revert", "rm", "show", "stash", "status",
                "submodule", "switch", "tag", "worktree", "cat-file", "for-each-ref", "symbolic-ref", "update-ref",
                "help", "version", "shortlog", "range-diff", "sparse-checkout", "cherry", "count-objects", "fsck",
                "gui", "hash-object", "init-db", "maintenance", "name-rev", "prune", "repack", "send-email",
                "verify-commit", "show-ref", "send-pack", "var", "whatchanged", "difftool", "mergetool"}
# Subcommands that neither push nor run a command they are given: a line made of these may mention a push.
GIT_SAFE = {"status", "log", "show", "diff", "add", "commit", "fetch", "branch", "checkout", "switch", "restore",
            "config",
            "rev-parse", "ls-files", "ls-remote", "ls-tree", "grep", "blame", "tag", "stash", "merge-base",
            "describe", "cat-file", "for-each-ref", "shortlog", "reflog", "remote", "rm", "mv", "reset", "init",
            "clone", "notes", "show-ref", "symbolic-ref", "update-ref", "worktree", "merge", "cherry-pick", "revert",
            "am", "apply", "format-patch", "rev-list", "range-diff", "help", "version", "count-objects", "var"}
GIT_MOVES = ("--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env", "--super-prefix")
SAFE_COMMANDS = {"grep", "rg", "egrep", "fgrep", "cat", "head", "tail", "wc", "ls", "echo", "printf", "sort", "uniq",
                 "cut", "tr", "diff", "jq", "less", "more", "test", "[", "true", "false", "cd", "pushd", "popd", "pwd",
                 "nl", "column", "mkdir", "touch", "date", "sleep", "which", "type", "basename", "dirname", "realpath"}


def git(d, *args, configs=(), timeout=30):
    """stdout of a git command in `d` (with -c configs), stripped; None when it fails."""
    cmd = ["git", "-C", d]
    for c in configs:
        cmd += ["-c", c]
    try:
        r = subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except subprocess.TimeoutExpired:
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def git_call(words, d):
    """(folder, -c configs, moves the repository, subcommand, its arguments) of a git command (`git-push`: push)."""
    if os.path.basename(words[0]) == "git-push":
        return d, [], False, "push", words[1:]
    i, configs, moves = 1, [], False
    while i < len(words) and words[i].startswith("-"):
        w = words[i]
        if w == "-C" and i + 1 < len(words):
            d = resolve(d, words[i + 1])
            i += 2
        elif w == "-c" and i + 1 < len(words):
            configs.append(words[i + 1])
            i += 2
        elif w in GIT_MOVES:
            moves, i = True, i + 2
        elif w.startswith(tuple(m + "=" for m in GIT_MOVES)):
            moves, i = True, i + 1
        else:
            i += 1
    if i >= len(words):
        return d, configs, moves, None, []
    return d, configs, moves, words[i], words[i + 1:]


def alias_value(d, sub, configs, aliases):
    value = None
    for c in configs:
        m = re.fullmatch(r"alias\.([^=]+)=(.*)", c, re.S | re.I)
        if m and m.group(1).lower() == sub.lower():
            value = m.group(2)
    if value is None:
        value = aliases.get(sub.lower())
    if value is None and sub not in GIT_BUILTINS and d is not None and os.path.isdir(d):
        value = git(d, "config", "--get", "alias." + sub, configs=configs)
    return value


def shell_alias(d, sub, configs, aliases):
    """The shell command of a `!` alias, read as a line of its own; None for another command."""
    if sub is None:
        return None
    value = alias_value(d, sub, configs, aliases)
    return value[1:] if value and value.startswith("!") else None


def alias_pushes(d, sub, configs, aliases, depth=0):
    """A git alias that pushes: given by -c on the line, set earlier on the line, or set in the clone."""
    if depth > 3 or sub is None:
        return False
    value = alias_value(d, sub, configs, aliases)
    if not value:
        return False
    if PUSH_WORD.search(value):
        return True
    first = value.split()[0] if value.split() else ""
    return not value.startswith("!") and first not in GIT_BUILTINS and alias_pushes(d, first, configs, aliases,
                                                                                     depth + 1)


class Push:
    """A push: folder (None when it cannot be told), remote ("" the default one, None when it cannot be told, or a
    name or URL), refspecs, every branch, every tag, the -c configs of the line, its kind, and a reason to refuse it
    outright."""

    def __init__(self, d, remote="", refspecs=(), every_branch=False, tags=False, configs=(), kind="git",
                 refuse=None):
        self.dir, self.remote, self.refspecs = d, remote, list(refspecs)
        self.every_branch, self.tags, self.configs, self.kind, self.refuse = every_branch, tags, list(configs), kind, \
            refuse

    def __repr__(self):
        return "Push(%r, %r, %r, every_branch=%r, tags=%r, kind=%r, refuse=%r)" % (
            self.dir, self.remote, self.refspecs, self.every_branch, self.tags, self.kind, self.refuse)


PUSH_VALUE = {"-o", "--push-option", "--receive-pack", "--exec"}
NOT_SENT = {"--delete", "-d", "--dry-run", "-n"}


def git_push(args, d, configs):
    """The Push of `git push <args>`, or "none" when it sends nothing (a deletion, a dry run)."""
    remote, pos, flags, repo_opt = "", [], set(), False
    j = 0
    while j < len(args):
        a = args[j]
        if a == "--":
            pos += args[j + 1:]
            break
        if a in PUSH_VALUE:
            j += 2
            continue
        if a == "--repo":
            remote, repo_opt, j = (args[j + 1] if j + 1 < len(args) else ""), True, j + 2
            continue
        if a.startswith("--repo="):
            remote, repo_opt, j = a.split("=", 1)[1], True, j + 1
            continue
        if a.startswith("--"):
            flags.add(a.split("=", 1)[0])
            if a.startswith("--recurse-submodules=") and a.split("=", 1)[1] in ("on-demand", "only"):
                flags.add("submodules")
        elif a.startswith("-") and len(a) > 1:
            for k, ch in enumerate(a[1:]):
                if ch == "o":                                       # -o takes a value: the rest, or the next word
                    j += 0 if a[k + 2:] else 1
                    break
                flags.add("-" + ch)
        else:
            pos.append(a)
        j += 1
    if flags & NOT_SENT:
        return "none"
    if pos and not repo_opt:
        remote, pos = pos[0], pos[1:]
    specs, k = [], 0
    while k < len(pos):
        if pos[k] == "tag" and k + 1 < len(pos):
            specs.append("refs/tags/" + pos[k + 1])
            k += 2
        else:
            specs.append(pos[k])
            k += 1
    if "$" in remote or "`" in remote:
        remote = None
    p = Push(d, remote, specs, every_branch=bool(flags & {"--all", "--mirror", "--branches"}),
             tags=bool(flags & {"--tags", "--mirror"}), configs=configs)
    if "submodules" in flags:
        p.refuse = "a push with --recurse-submodules sends the submodules' commits too: push each from its own folder"
    return p


def record_alias(sub, args, aliases):
    """`git config [options] alias.X value` on the line: the alias exists for the commands after it."""
    if sub != "config":
        return
    rest = [a for a in args if not a.startswith("-") and a not in ("set", "--add")]
    if len(rest) >= 2 and rest[0].lower().startswith("alias."):
        aliases[rest[0][6:].lower()] = rest[1]


def pushes(command, cwd, depth=0, state=None):
    """The pushes a shell line makes, in order (see Push). `state` is shared by the line and every command nested in
    it (bash -c, a script, a `!` alias, a substitution): a change of the remotes or of git's configuration anywhere
    in it holds for the pushes after it."""
    if state is None:
        state = {"changed": False}      # the line edits the remotes or the configuration before a push
    try:
        segs = parse(command)
    except ValueError:
        return [Push(cwd, None, kind="unread")] if names_push(command) else []
    moves = moves_repository(segs)
    found = []
    walk(segs, cwd, depth, found, moves, {}, command, state)
    return found


GIT_FILE = re.compile(r"(?:^|/)(?:\.git/(?:[^/]+/)*config(?:\.worktree)?|git/config|\.?gitconfig)$", re.I)
# a clone's git configuration (a submodule's and a worktree's too), the user's (~/.gitconfig, ~/.config/git/config)


def writes_git_file(seg, words, here):
    """A command other than git that names a git configuration file as an argument (an option's value aside) or
    writes one with a redirection; a read (`cat`, `grep` and the like) counts only by its redirection."""
    names = list(seg.outputs)
    if os.path.basename(words[0]) not in SAFE_COMMANDS:
        names += [w.split("=", 1)[-1] for w in words[1:]]
    for w in names:
        w = os.path.expanduser(w)
        if here and not os.path.isabs(w):
            w = os.path.join(here, w)
        if GIT_FILE.search(os.path.normpath(w).replace(os.sep, "/")):
            return True
    return False


def remote_changes(args):
    """`git remote <args>` changes the remotes: anything but a list or a read (-v, show, get-url)."""
    rest = [a for a in args if a not in ("-v", "--verbose")]
    return bool(rest) and rest[0] not in ("show", "get-url")


def config_changes(args):
    """`git config <args>` changes the configuration: anything but a read (--get…, -l, --list, `get`, `list`, a key
    alone)."""
    if any(a in ("--unset", "--unset-all", "--add", "--replace-all", "--rename-section", "--remove-section", "-e",
                 "--edit", "set", "unset", "rename-section", "remove-section", "edit") for a in args):
        return True
    plain = [a for a in args if not a.startswith("-")]
    if plain[:1] in (["get"], ["list"]) or any(a in ("--get", "--get-all", "--get-regexp", "--get-urlmatch",
                                                     "--get-color", "--get-colorbool", "-l", "--list") for a in args):
        return False                    # `get` and `list` are reads only as the subcommand, not as a value
    return len(plain) != 1


def alias_changes(d, sub, configs, aliases, depth=0):
    """A git alias (without `!`) that changes the remotes or git's configuration, through other aliases too."""
    if depth > 3 or sub is None or sub in GIT_BUILTINS:
        return False
    value = alias_value(d, sub, configs, aliases)
    if not value or value.startswith("!"):
        return False
    try:
        words = shlex.split(value)
    except ValueError:
        return True                     # an alias that cannot be read: it may change the remotes
    while words and words[0].startswith("-"):
        words = words[2:] if words[0] in ("-c", "-C") else words[1:]    # git's own options (-p, -c a=b)
    first = words[0].lower() if words else ""
    if first == "config" and config_changes(words[1:]) or first == "remote" and remote_changes(words[1:]):
        return True
    return alias_changes(d, first, configs, aliases, depth + 1)


def walk(segs, here, depth, found, moves, aliases, line, state):
    folders = Folders(here)
    sourced = False             # the line sources a script or evals code that may move the folder or the repository
    for seg in segs:
        folders.enter(seg)
        here = folders.here
        for sub in seg.subs:
            walk(sub, here, depth, found, moves, aliases, line, state)  # a substitution runs from here, in a subshell
        _, words = command(seg.words)
        if not words or folders.move(seg, words):
            continue
        name = os.path.basename(words[0])
        if (re.search(r"[$`]", words[0]) or UNKNOWN in words[0]) and any(
                (w == "config" and config_changes(words[i + 2:])) or (w == "remote" and remote_changes(words[i + 2:]))
                or w.lower().startswith(("remote.", "url.", "alias.")) for i, w in enumerate(words[1:])):
            state["changed"] = True     # a git named by a variable may be changing the remotes before a push
        if name not in ("git", "git-push") and writes_git_file(seg, words, here):
            state["changed"] = True     # a tool that may write a git configuration file
        kind, payload, flags = unwrap(words)
        if kind == "file" and os.path.basename(payload) == "pret.sh":
            found.append(after_change(Push(here, kind="pret.sh"), state))
            continue
        if kind in ("script", "file", "stdin"):
            text = payload if kind == "script" else read_script(here, payload) if kind == "file" else \
                stdin_text(seg, here)
            if name in ("source", ".", "eval") and not seg.apart and (text is None or MOVES_AFTER.search(text)):
                sourced = True
            if text is None or depth >= 4:
                if kind == "stdin" or names_push(line if text is None else text):
                    found.append(Push(here, None, kind="unread"))       # a shell fed by a pipe: its push unseen
                continue
            found += pushes_in(text, here, depth + 1, state)
            continue
        chdir = next((f[6:] for f in flags if f.startswith("chdir:")), None)
        d = resolve(here, chdir) if chdir else here
        words = payload
        if not words:
            continue
        name = os.path.basename(words[0])
        if name == "pret.sh":
            found.append(after_change(Push(d, kind="pret.sh"), state))
            continue
        if name == "gh" and words[1:2] == ["repo"] and words[2:3] in (["create"], ["new"], ["fork"]):
            if words[2] != "fork" and any(w == "--push" or w.startswith("--push=") for w in words[3:]):
                found.append(Push(d, refuse="gh repo create --push sends commits the guard does not see: create the "
                                            "repository, then push with git push in a command of its own"))
                continue
            if any(w.startswith(("--source", "--remote", "-s")) or w == "-r" for w in words[3:]):
                state["changed"] = True     # it adds or rewrites a remote of the clone
            continue
        if name == "gh" and words[1:3] == ["pr", "create"] and not any(
                w in ("-H", "--head") or w.startswith(("--head=", "-H")) for w in words[3:]):
            found.append(after_change(Push(d, "", kind="gh pr create"), state))     # it may push the branch first
            continue
        if name in ("git", "git-push"):
            gd, configs, gmoves, sub, args = git_call(words, d)
            p = None
            if sub is not None and (re.search(r"[$`{}*?\[]", sub) or UNKNOWN in sub):
                p = Push(gd, refuse="a git subcommand the hook cannot read (a variable, a substitution, a wildcard): "
                                    "write it plainly")
            elif sub == "push":
                p = git_push(args, gd, configs)
            elif sub == "send-pack":
                p = Push(gd, refuse="git send-pack: push with git push, from the clone's folder")
            elif sub == "submodule" and "foreach" in args and PUSH_WORD.search(" ".join(args)):
                p = Push(gd, refuse="a push inside `git submodule foreach`: push each submodule from its own folder")
            elif sub == "subtree" and "push" in args:
                p = Push(gd, refuse="git subtree push sends commits the guard does not see: split to a branch "
                                    "(git subtree split -b <branch>), then push that branch")
            elif shell_alias(gd, sub, configs, aliases) is not None:
                found += pushes_in(shell_alias(gd, sub, configs, aliases), gd, depth + 1, state)
                continue
            elif alias_pushes(gd, sub, configs, aliases):
                p = Push(gd, None, every_branch=True, configs=configs, kind="alias")
            if p == "none":
                continue
            if p is not None:
                if "fanout" in flags:
                    p.every_branch, p.remote = True, None
                if state["changed"] and not p.refuse:
                    p.refuse = ("this line changes the remotes or git's configuration before it pushes: make that "
                                "change in one command and push in the next, so that the guard reads where it goes")
                if (gmoves or moves) and not p.refuse:
                    p.refuse = ("a push with --git-dir, --work-tree or a variable such as GIT_DIR or HOME, which move "
                                "the repository or its configuration: run it from the clone's folder with plain git")
                if sourced and not p.refuse:
                    p.refuse = ("this line sources a script or evals code that may change the folder or git's "
                                "variables before it pushes: push in a command of its own")
                found.append(p)
                continue
            record_alias(sub, args, aliases)
            if alias_changes(gd, sub, configs, aliases):
                state["changed"] = True
            if (sub == "config" and config_changes(args)) or (sub == "remote" and remote_changes(args)):
                state["changed"] = True
            if sub in GIT_SAFE:
                continue
        elif name not in SAFE_COMMANDS and name != "gh" and script_on_path(d, words[0]):
            text = read_script(d, script_on_path(d, words[0]))
            if text is not None and depth < 4:
                found += pushes_in(text, d, depth + 1, state)
                continue
        elif name in SAFE_COMMANDS or (name == "gh" and words[1:3] != ["repo", "sync"]):
            continue
        if names_push(seg.text()):
            found.append(Push(d, None, kind="unread"))


def after_change(p, state):
    if state["changed"]:
        p.refuse = ("this line changes the remotes or git's configuration before it pushes: make that change in one "
                    "command and push in the next, so that the guard reads where it goes")
    return p


def pushes_in(text, here, depth, state=None):
    if here is None and names_push(text):
        return [Push(None, None, kind="unread")]
    return pushes(text, here, depth, state)


def default_remote(d, configs):
    branch = git(d, "symbolic-ref", "-q", "--short", "HEAD")
    keys = (["branch.%s.pushRemote" % branch] if branch else []) + ["remote.pushDefault"] + \
        (["branch.%s.remote" % branch] if branch else [])
    for key in keys:
        value = git(d, "config", "--get", key, configs=configs)
        if value:
            return value
    return "origin"


def targets(p):
    """(owner/name, URL) of each repository of the organization the push can send to."""
    d, cfg = p.dir, p.configs
    if p.remote is None:
        names = (git(d, "remote", configs=cfg) or "").split()
    else:
        names = [p.remote or default_remote(d, cfg)]
    out = {}
    for r in names:
        urls = git(d, "remote", "get-url", "--push", "--all", r, configs=cfg)
        if urls is None:
            urls = git(d, "ls-remote", "--get-url", r, configs=cfg) or r
        for u in urls.splitlines():
            name = org_repository(u.strip())
            if name:
                out.setdefault(name, u.strip())
    return list(out.items())


def org_repository(url):
    """owner/name when a URL names a repository of the organization (decoded, its path normalized), else None; a URL
    that names the organization in another way counts, with the name read as well as it can be."""
    u = urllib.parse.unquote(url)
    m = re.match(r"^([a-z][\w+.-]*://[^/]*|[^/:@]*@[^/:]*:|)(.*)$", u, re.I)
    path = posixpath.normpath("/" + m.group(2)) if m else u
    found = ORG_URL.search(path)
    if found:
        return "%s/%s" % (ORG, found.group(1))
    if not re.search(ORG, u, re.I):
        return None
    loose = re.search(r"%s\W+([\w.-]+?)(?:\.git)?\W*$" % ORG, u, re.I)
    return "%s/%s" % (ORG, loose.group(1) if loose else "?")


# ---------------------------------------------------------------- 1. the guard before a push

def python_with_yaml():
    """An interpreter with the guard's pinned PyYAML: a virtual environment the plugin fills once from the guard's
    hashed requirements (install-tools.sh --python-only) in its data directory, made in a folder of its own and moved
    in place only once complete; this interpreter only when that cannot be done (offline) and it has PyYAML."""
    data = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), "garde-plugin")
    py = os.path.join(data, "venv", "bin", "python")
    if os.path.exists(os.path.join(data, "venv", ".complete")):
        return py
    os.makedirs(data, exist_ok=True)
    work = tempfile.mkdtemp(dir=data, prefix="install-")
    try:
        subprocess.run(["bash", os.path.join(ROOT, "install-tools.sh"), work, "--python-only"], check=True,
                       capture_output=True, timeout=max(10, min(240, remaining() - 120)))
        open(os.path.join(work, "venv", ".complete"), "w").close()
        shutil.rmtree(os.path.join(data, "venv"), ignore_errors=True)
        os.replace(os.path.join(work, "venv"), os.path.join(data, "venv"))
        return py
    except (subprocess.SubprocessError, OSError):
        try:
            import yaml  # noqa: F401
            return sys.executable
        except ImportError:
            raise RuntimeError("no Python with PyYAML for the guard (install-tools.sh --python-only failed)")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def server_base(d, configs, url):
    """The commit of the repository's default branch, read on the server and fetched when missing; None if not."""
    out = git(d, "ls-remote", "--symref", url, "HEAD", configs=configs, timeout=60)
    lines = (out or "").splitlines()
    sha = next((x.split("\t")[0] for x in lines if x.endswith("\tHEAD") and not x.startswith("ref:")), None)
    ref = next((x[4:].split("\t")[0].strip() for x in lines if x.startswith("ref:")), None)
    if not sha or not re.fullmatch(r"[0-9a-f]{40,64}", sha):
        return None
    if git(d, "cat-file", "-e", sha + "^{commit}") is None:
        git(d, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", url, ref or sha, configs=configs, timeout=120)
        if git(d, "cat-file", "-e", sha + "^{commit}") is None:
            return None
    return sha


def pushed_commits(p):
    """(commits the push sends, None) or (None, the reason it cannot be told)."""
    d = p.dir

    def refs(prefix):
        fmt = "%(if)%(*objectname)%(then)%(*objectname)%(else)%(objectname)%(end)"
        return (git(d, "for-each-ref", "--format=" + fmt, prefix) or "").split()

    names = []
    if p.every_branch:
        names += refs("refs/heads/")
    if p.tags:
        names += refs("refs/tags/")
    specs = list(p.refspecs)
    if not specs and not (p.every_branch or p.tags):
        remote = p.remote if p.remote is not None else ""
        remote = remote or default_remote(d, p.configs)
        specs = (git(d, "config", "--get-all", "remote.%s.push" % remote, configs=p.configs) or "").split()
        mirror = (git(d, "config", "--bool", "--get", "remote.%s.mirror" % remote, configs=p.configs) or "") == "true"
        matching = (git(d, "config", "--get", "push.default", configs=p.configs) or "") == "matching"
        if mirror or matching or (p.remote is None and p.kind != "unread"):
            names += refs("refs/heads/") + (refs("refs/tags/") if mirror else [])
    if not specs and not names:
        names.append("HEAD")
    for spec in specs:
        if "$" in spec or "`" in spec:
            names += refs("refs/heads/")                            # a refspec that cannot be told: every branch
            continue
        if spec.lstrip("+") == ":":
            names += refs("refs/heads/")                            # matching: every branch the remote has
            continue
        src = spec.lstrip("+").split(":", 1)[0]
        if not src:
            continue                                                # a deletion
        if "*" in src:
            names += refs("refs/tags/" if src.startswith("refs/tags/") else "refs/heads/")
            continue
        names.append(src)
    out = []
    for name in dict.fromkeys(names):
        sha = git(d, "rev-parse", "-q", "--verify", name + "^{commit}")
        if not sha:
            if re.fullmatch(r"[0-9a-f]{40,64}", name):
                continue                                            # a tag of a tree or a blob: no commit
            return None, "cannot tell which commit `%s` is in %s: name an existing branch plainly" % (name, d)
        out.append(sha)
    return list(dict.fromkeys(out)), None


def repo_id(repo):
    if os.environ.get("GARDE_REPO_ID", "").isdigit():
        return os.environ["GARDE_REPO_ID"]
    if not shutil.which("gh"):
        return None
    try:
        r = subprocess.run(["gh", "api", "repos/" + repo, "--jq", ".id"], capture_output=True, text=True, timeout=15)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip().isdigit() else None


def guard_before_push(p):
    """None when the push may go on, else the reason to deny it."""
    if p.refuse:
        return p.refuse
    if p.dir is None:
        return ("cannot tell the folder this push runs in (a variable or a substitution in `cd` or `git -C`, a `popd` "
                "past the line): run it from the clone's folder, named plainly")
    if not os.path.isdir(p.dir):
        return "the folder of this push, %s, does not exist" % p.dir
    try:
        clone = subprocess.run(["git", "-C", p.dir, "rev-parse", "--git-dir"], capture_output=True, timeout=60,
                               env=dict(os.environ, GIT_TERMINAL_PROMPT="0")).returncode == 0
    except subprocess.TimeoutExpired:
        return "git did not tell within 60 s whether %s is a clone, so this push is refused: retry" % p.dir
    if not clone:
        return None                                                 # not a clone: git push fails by itself
    top = git(p.dir, "rev-parse", "--show-toplevel") or p.dir      # a push run from a folder inside the clone
    tools = os.environ.get("GARDE_TOOLS")
    py = None
    for repo, url in targets(p):
        base = server_base(p.dir, p.configs, url)
        if not base:
            return ("cannot read the default branch of %s on the server (%s), which the guard compares with: check "
                    "the network or the credentials, then push again" % (repo, url))
        heads, why = pushed_commits(p)
        if why:
            return why
        rid = repo_id(repo)
        py = py or python_with_yaml()
        with tempfile.TemporaryDirectory() as tmp:
            os.symlink(ROOT, os.path.join(tmp, "garde"))            # garde.py reads its files from <dir>/garde/
            for head in heads:
                merge_base = git(p.dir, "merge-base", base, head)
                if not merge_base:
                    return ("%s has no common history with the default branch of %s (an orphan branch, or a shallow "
                            "clone: git fetch --unshallow): the guard cannot tell what it changes" % (head[:12], repo))
                if merge_base == head:
                    continue
                if remaining() < 20:
                    return ("the guard ran out of time before analysing %s: push fewer branches at once (or retry, "
                            "its tools are now installed)" % head[:12])
                cmd = [py, os.path.join(ROOT, "garde.py"), "analyse", "--target", top, "--garde", tmp, "--base",
                       merge_base, "--head", head, "--repo", repo, "--repo-id", rid or "0"]
                if tools and os.path.isdir(tools):
                    cmd += ["--tools", tools]
                limit = max(10, min(240, remaining() - 10))
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=limit)
                except subprocess.TimeoutExpired:
                    return ("the guard's analysis of %s of %s did not finish within %d s, so this push is refused (a "
                            "timeout is never a pass): retry once; if it fails again, report it to the owner, never "
                            "push around the guard" % (head[:12], repo, limit))
                try:
                    result = json.loads(r.stdout)
                except ValueError:
                    raise RuntimeError("garde.py analyse gave no result: %s" % r.stderr.strip()[-500:])
                if result.get("blocks"):
                    why = "; ".join("%s %s" % (c, m) for c, m in result["blocks"])
                    note = "" if rid else " (repository id unknown: exceptions not read; set GARDE_REPO_ID if one applies)"
                    return "the guard blocks %s of %s (level %s): %s%s. Fix the cause; never work around the guard." % (
                        head[:12], repo, result.get("level"), why, note)
    return None


# ---------------------------------------------------------------- 2. no unsigned approval


# ---------------------------------------------------------------- entry point


UNSIGNED = re.compile(r"Owner-approval:\s*[0-9a-f]{40}(?![0-9a-f])(?!\s+gA1\.)", re.I)


def unsigned_approval(tool, tool_input):
    """An approval line without the owner's signature, in a command or a GitHub tool call: the lock does not count it
    (garde/approval.py), and a session never writes one. Only a mistake is caught here: a session can switch hooks off,
    the lock is the barrier."""
    if tool not in SHELL_TOOLS and not tool.startswith("mcp__"):
        return None
    text = json.dumps(tool_input, ensure_ascii=False).replace("\\n", "\n")
    if UNSIGNED.search(text):
        return ("an Owner-approval line without the owner's signature: the lock counts only the line the approval "
                "page gives once the owner has signed it (post it unchanged), or a line the owner types himself on "
                "GitHub")
    return None


def main():
    ev = json.load(sys.stdin)
    tool, tool_input = ev.get("tool_name", ""), ev.get("tool_input") or {}
    cwd = ev.get("cwd") or os.getcwd()
    why = unsigned_approval(tool, tool_input)
    if why:
        return deny(why)
    if tool in SHELL_TOOLS:
        for p in pushes(str(tool_input.get("command", "")), cwd):
            why = guard_before_push(p)
            if why:
                return deny(why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
