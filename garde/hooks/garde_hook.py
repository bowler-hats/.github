#!/usr/bin/env python3
"""PreToolUse hook of the `garde` plugin: the guard before the push, no unsigned approval, no private name in public.

It guards against a session's mistakes and the instructions slipped to it that it would follow naively, not against a
session that sets out to evade it (a session can switch hooks off): the required guard on the pull request is the
barrier for pushes, the lock (`garde/approval.py`) for approvals. Three checks, on the tool call Claude Code passes on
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
   cannot be told), with the configuration given on the line. gitleaks runs on the pushed commits (GH-69), installed
   once in the plugin's data directory for this computer; actionlint, zizmor and G10 run in the required guard on the
   pull request (all of them here too when GARDE_TOOLS names the pinned tools).
2. A command or a GitHub MCP tool call that holds `Owner-approval: <sha>` without the owner's signature after it: the
   lock would not count it, and a session never writes one (the owner signs on the approval page; the typed fallback
   is off since GH-53).
3. No private name published to a public repository of the organization: the commit messages, added lines, added or
   renamed paths and pushed branch and tag names of a push (inside check 1, from the merge base with the server's
   default branch); the text of a `gh` command that writes to a repository (`gh pr|issue|release` create, edit,
   comment, review, close, merge, reopen; `gh api` with a method other than GET; target from -R, a URL, the API path,
   GH_REPO or the remotes, unknown for GraphQL), the words, heredocs, here-strings and substitutions of that command
   only, `--body-file`, `-F key=@file`, `--input` and `$(cat file)`; every string of a GitHub MCP tool call that is
   not a read on a repository of the organization. The names come from `private-names.txt`, read on the default
   branch of the server (fetched first, last fetched when that fails, never the working tree; when no clone has it
   yet, every clone of the organization is fetched) in every sibling clone of an organization's repository that
   tracks it; one entry per line, `#` a comment, `=` before an entry for its exact case (any case otherwise, after
   Unicode case folding), always a whole word, numbered across the lists as tools/pret.sh numbers them. A denial
   names the entry's number and the place, never the name. Visibility from GitHub's API, once per run (404: private;
   any other failure: treated as public, so with no list found a write is refused: fail closed); a private
   repository is not checked. A public target with no list, or whose text the hook cannot read (a pipe on standard
   input, a missing file), is denied. Nothing is read (no git, no network) for a command that neither
   pushes nor runs `gh`.

Exit 0 with nothing printed lets the call go on to the usual permission checks; a denial is a JSON
`permissionDecision: deny` with its reason. A crash or a timeout blocks the call too (`onFailure: block` in
hooks.json). Standard library only; the analysis runs garde.py with an interpreter that has PyYAML.
"""

import itertools
import hashlib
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
        self.herestrings, self.piped = [], False                    # piped: it reads what the one before it writes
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
        elif r == "string":
            state["seg"].herestrings.append(w)
        elif r in ("heredoc", "heredoc-"):
            pending.append((w, r == "heredoc-", state["seg"], not quoted))
        elif r is None:
            state["seg"].words.append(w)
        state["word"], state["redirect"] = None, None

    def end_segment():
        end_word()
        s = state["seg"]
        if s.words or s.heredocs or s.herestrings or s.subs or s.inputs or s.outputs or any(p[2] is s for p in pending):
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
            state["seg"].apart = state["seg"].piped = op in ("|", "|&")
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


VARIABLE = re.compile(r"\$\{?(\w+)(?::?[-=]([^}]*))?")       # its name, its default
DECLARE = ("export", "declare", "typeset", "readonly", "local")
READS_SCRIPTS = re.compile(r"check|fmt|lint|edit|page|diff|cmp|cat|grep|py|node", re.I)    # $SHELLCHECK x.sh runs nothing


def is_shell(word, shells):
    """Whether a word names a shell, with nothing after it but options: its name or path, a variable known to hold one,
    a variable whose default is one. A value that holds a script too (`run="bash x.sh"`) is not followed."""
    word, *rest = word.split() or [""]
    if any(not w.startswith("-") for w in rest):
        return False
    var = VARIABLE.match(word)
    if var:
        return var.group(1) in shells or os.path.basename(var.group(2) or "") in SHELLS
    return os.path.basename(word) in SHELLS


def track_shells(env, words, shells):
    """Keep the variables that hold a shell's name, as the line sets them."""
    set_here = dict(env)
    if words and words[0] in DECLARE:
        set_here.update(w.split("=", 1) for w in words[1:] if ASSIGN.match(w))
    for name, value in set_here.items():
        (shells.add if is_shell(value, shells) else shells.discard)(name)


def named_shell(words, here, shells):
    """Whether the command is a shell named by a variable or a substitution: $BASH, $SHELL, a variable the line gives a
    shell's name, or anything unknown given a shell script to run (a line that names a push stays unread)."""
    if not words or not (re.search(r"[$`]", words[0]) or UNKNOWN in words[0]) or re.search(r"/[\w.-]+$", words[0]):
        return False                                                # a plain name, or one that ends a path: read as it is
    if is_shell(words[0], shells):
        return True                                                 # what it is given to run is read, or refused
    first = next((w for w in words[1:] if not w.startswith("-")), None)
    return bool(first) and not READS_SCRIPTS.search(words[0]) and not names_push(" ".join(words)) and \
        is_shell_script(here, first)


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


def unwrap(words, here=None, shells=("BASH", "SHELL")):
    """What a command runs: ("cmd", words, flags), ("script", text, flags) for a shell's -c, eval, watch, `script -c`,
    `su -c` or `env -S`, ("file", path, flags) for a shell or `source` given a file, ("stdin", None, flags) for a shell
    reading its input. Flags: "fanout" (xargs, parallel: arguments come from elsewhere), "chdir:<dir>" (env -C),
    "named" (a shell named by a variable)."""
    flags = []
    while words:
        if named_shell(words, here, shells):
            words = ["bash"] + words[1:]
            flags.append("named")
        name, args = os.path.basename(words[0]), words[1:]
        if name in SHELLS:
            i, has_c, has_s = 0, False, False
            while i < len(args) and args[i][:1] in "-+" and args[i] not in ("-", "--"):
                a = args[i]
                if a in ("--rcfile", "--init-file"):
                    i += 2
                    continue
                if a.startswith("--"):
                    i += 1
                    continue
                letters = a[1:]
                has_c = has_c or "c" in letters
                has_s = has_s or "s" in letters     # -s: the script comes on standard input, the words after are its
                #                                     arguments
                i += 1 + letters.count("o") + letters.count("O")   # -o NAME, -euo NAME, -oe NAME: one word each
            i += 1 if i < len(args) and args[i] == "--" else 0
            if has_c:
                return "script", (args[i] if i < len(args) else ""), flags
            if has_s:
                return "stdin", None, flags
            return ("file", args[i], flags) if i < len(args) else ("stdin", None, flags)
        if name == "command" and args[:1] in (["-v"], ["-V"]) and args[1:] and args[1].startswith("$"):
            return "cmd", words, flags              # says where a command is, runs nothing; `command -v bash` stays
            #                                         unread: `s=$(command -v bash)` is a shell under another name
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


# The `gh` commands that write no file of their own.
GH_PRINTS = re.compile(r"gh (?:api|search|(?:issue|label|pr|release|repo|run|workflow) (?:list|view)|"
                       r"pr (?:checks|diff|status)|(?:issue|pr) comment)(?: |$)")


def beside_gh(line):
    """What a script the hook cannot read may hold of its line: the words of every command but the `gh` ones that only
    print, which are read on their own (GH-175). Only in a plain sequence of commands: with a pipeline, a group, a
    substitution, a file written, `exec` or a shell keyword, what a `gh` prints may become the script. The whole line
    counts then."""
    try:
        segs = parse(line)
    except ValueError:
        return line
    rest = []
    for s in segs:
        words = command(s.words)[1]
        if (s.piped or s.group or s.subs or s.defines or set(s.outputs) - {"/dev/null"} or words != s.words
                or words[:1] in (["exec"], ["{"], ["}"], ["eval"])):
            return line
        prints = words[:1] == ["gh"] and GH_PRINTS.match(" ".join(words))
        if words[:1] == ["gh"] and (not prints or s.inputs):      # `1<>file` writes the file it names
            return line
        if not prints:
            rest.append(" ".join([s.text()] + s.herestrings))
    return "\n".join(rest)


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
                 "nl", "cmp", "column", "mkdir", "touch", "date", "sleep", "which", "type", "basename", "dirname", "realpath"}

# GH-109: sed that prints lines by number names a push word only as data (`sed -n 1,5p tools/pret.sh`). Only in its
# plainest form: a command of the line itself (not in a substitution, `bash -c`, `eval`, a script), run by its bare
# name, with no assignment before it, no option that writes or reads a script (-i, -f), no command but p, q and = (its
# e, w, r and s///e run or write), alone (no pipeline, background job or group, whose output could become a script
# the line runs later), with no redirection and no unquoted heredoc (its substitutions run), on a line that names none
# of PATH, BASH_ENV, ENV, LD_*, DYLD_*, defines no function, runs no command that can set a variable or change how
# commands are found (`read`, `printf`, `eval`, `alias`, `hash`, `exec`...) and sends no block's output to a file
# (`{ ...; } > f`). Anything else stays an unread push. A Python program is not read this way: what it reaches cannot
# be told from its text (a review found five ways around a syntax-tree check, 28/12/2026).
SED_OPTIONS = {"-n", "--quiet", "--silent", "-E", "-r", "--regexp-extended", "-s", "--separate", "-u", "--unbuffered",
               "-z", "--null-data", "--posix"}
SED_LINES = re.compile(r"\s*(?:(?:\d+|\$)(?:\s*,\s*(?:\d+|\$|\+\d+))?\s*[pq=]?\s*)?(?:;\s*(?:(?:\d+|\$)(?:\s*,\s*"
                       r"(?:\d+|\$|\+\d+))?\s*[pq=]?\s*)?)*")
LOOKUP_NAME = re.compile(r"(?<![\w$])(?:PATH|BASH_ENV|ENV|LD_\w*|DYLD_\w*)(?!\w)")
SETS_NAMES = {"eval", "source", ".", "trap", "declare", "typeset", "local", "export", "readonly", "read", "mapfile",
              "readarray", "unset", "printf", "let", "set", "getopts", "coproc", "wait", "exec", "alias", "hash",
              "enable", "function", "builtin", "command"}


def plain_line(segs):
    """The line changes neither how commands are found nor where their output goes (see read_only_sed)."""
    for seg in all_segments(segs):
        if seg.defines or any(LOOKUP_NAME.search(w) for w in seg.words):
            return False                                    # PATH, LD_PRELOAD... named anywhere, set or not
        env, words = command(seg.words)
        if seg.outputs and not words:
            return False                                    # `{ ...; } > f`, `done > f`: a block's output to a file
        if words and os.path.basename(words[0]) in SETS_NAMES:
            return False                                    # a command that may set a variable or change a lookup
    return True


def read_only_sed(env, words, seg, state):
    if words[0] != "sed" or id(seg) not in state.get("top", ()) or env or seg.apart or seg.group or seg.outputs or \
            seg.inputs or seg.herestrings or any(seg.open_heredocs) or not state.get("plain"):
        return False
    scripts, i = [], 1
    while i < len(words):
        w = words[i]
        if w in ("-e", "--expression") and i + 1 < len(words):
            scripts.append(words[i + 1])
            i += 2
            continue
        if w.startswith("--expression="):
            scripts.append(w.split("=", 1)[1])
        elif w in SED_OPTIONS:
            pass
        elif w.startswith("-") and w != "-":
            return False                                    # -i, -f, -l and the rest: not a plain read
        elif not scripts:
            scripts.append(w)
        i += 1
    return bool(scripts) and all(SED_LINES.fullmatch(x) for x in scripts)


def copy_keeps_name(words):
    """`cp <file> <...>/pret.sh` (GH-144): the copy keeps the name the hook knows, so its run is still seen. Any other
    destination, option or word the shell works out stays an unread push: `cp tools/pret.sh /tmp/a; /tmp/a`."""
    return len(words) == 3 and words[0] == "cp" and os.path.basename(words[2]) == "pret.sh" and not any(
        w.startswith("-") or UNKNOWN in w or re.search(r"[$`*?\[{]", w) for w in words[1:])


# GH-166: `bash -n x.sh` checks a script's syntax and runs nothing, yet the hook reads that script as if it ran. A line
# passes only when its whole text is such checks, with `cd <folder>` and `echo <words>` around them, in letters, digits
# and `_ . / -` alone: no quote, `$`, redirection, pipe or other command, since anything else on the line may run the
# checked script out of the hook's sight (`bash -n d.sh && bash "$S"`; reviews of 31/12/2026).
SYNTAX_CHECK = r"(?:ba)?sh -n(?: +[\w./][\w./-]*)+"
SYNTAX_STEP = r"(?:%s|cd +[\w./][\w./-]*|echo(?: +[\w./][\w./-]*)*)" % SYNTAX_CHECK
SYNTAX_LINE = re.compile(r"(?=(?:.*[;&] *)?%s)%s(?: *(?:&&|;) *%s)*(?: *;)?" % (SYNTAX_CHECK, SYNTAX_STEP, SYNTAX_STEP),
                         re.A)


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
        self.follow_tags = False
        self.what = ""              # for an unread one: the command that names a push, and the script it is read in

    def __repr__(self):
        return "Push(%r, %r, %r, every_branch=%r, tags=%r, kind=%r, refuse=%r)" % (
            self.dir, self.remote, self.refspecs, self.every_branch, self.tags, self.kind, self.refuse)


# The programs a denial may name: any other first word may be an argument read out of place (`keys=(<token> push)`).
NAMED = {"awk", "bash", "cp", "dash", "docker", "env", "eval", "find", "gawk", "gh", "git", "install", "ksh", "ln", "make",
         "mv", "node", "npm", "npx", "parallel", "perl", "php", "python", "python3", "rsync", "ruby", "sed", "sh", "source",
         "ssh", "tee", "xargs", "zsh"}


def named(words, state):
    """How a denial names a command: its program, when it is a known one, and the script it is read in, never its
    arguments (a token, a private name)."""
    program = os.path.basename(words[0]) if words else ""
    script = state.get("script") or ""
    parts = ["`%s`" % program if program in NAMED else "a command",
             "read in %s" % script if re.fullmatch(r"[\w.+-]{1,60}", script, re.A) else "read in a script" if script else ""]
    return " ".join(x for x in parts if x)


def unread(d, what):
    """A push, or a text that names one, that the hook cannot follow; `what` is its command, as `named` gives it."""
    p = Push(d, None, kind="unread")
    p.what = what
    return p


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
    p.follow_tags = "--follow-tags" in flags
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


def pushes(command, cwd, depth=0, state=None, pubs=None):
    """The pushes a shell line makes, in order (see Push). `state` is shared by the line and every command nested in
    it (bash -c, a script, a `!` alias, a substitution): a change of the remotes or of git's configuration anywhere
    in it holds for the pushes after it. The `gh` commands it runs are added to `pubs` (see Publish) when it is a
    list, kept in `state` for the nested commands."""
    if state is None:
        state = {"changed": False}      # the line edits the remotes or the configuration before a push
    if pubs is not None:
        state["pubs"] = pubs
    pubs = state.get("pubs")
    if depth == 0 and SYNTAX_LINE.fullmatch(command.strip(" \t\r\n")):
        return []
    try:
        segs = parse(command)
    except ValueError:
        if pubs is not None and GH_PUBLISH.search(command):
            pubs.append(Publish(cwd, None, None, command, (), unread=True))
        return [unread(cwd, named((), state))] if names_push(command) else []
    moves = moves_repository(segs)
    found = []
    state["plain"] = plain_line(segs) and state.get("plain", True)
    if depth == 0:
        state["top"] = {id(s) for s in segs}    # a sed passes only here: not in a substitution, bash -c, eval...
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
    pubs = state.get("pubs")    # the gh commands of the line, for the private names check (or None)
    folders = Folders(here)
    sourced = False             # the line sources a script or evals code that may move the folder or the repository
    fed = ""                    # the words of the pipeline up to this command
    for seg in segs:
        fed = " ".join([fed if seg.piped else "", seg.text()] + seg.herestrings)
        folders.enter(seg)
        here = folders.here
        for sub in seg.subs:
            walk(sub, here, depth, found, moves, aliases, line, state)  # a substitution runs from here, in a subshell
        env, words = command(seg.words)
        if pubs is not None:
            track_gh_repo(env, words)
        shells = state.setdefault("shells", {"BASH", "SHELL"})
        track_shells(env, words, shells)
        if not words or folders.move(seg, words):
            continue
        name = os.path.basename(words[0])
        if (re.search(r"[$`]", words[0]) or UNKNOWN in words[0]) and any(
                (w == "config" and config_changes(words[i + 2:])) or (w == "remote" and remote_changes(words[i + 2:]))
                or w.lower().startswith(("remote.", "url.", "alias.")) for i, w in enumerate(words[1:])):
            state["changed"] = True     # a git named by a variable may be changing the remotes before a push
        if name not in ("git", "git-push") and writes_git_file(seg, words, here):
            state["changed"] = True     # a tool that may write a git configuration file
        kind, payload, flags = unwrap(words, here, shells)
        if kind == "file" and os.path.basename(payload) == "pret.sh":
            found.append(after_change(Push(here, kind="pret.sh"), state))
            continue
        if kind in ("script", "file", "stdin"):
            text = payload if kind == "script" else read_script(here, payload) if kind == "file" else \
                stdin_text(seg, here)
            if name in ("source", ".", "eval") and not seg.apart and (text is None or MOVES_AFTER.search(text)):
                sourced = True
            if text is None or depth >= 4:
                if "named" in flags and kind == "stdin" and names_push(fed):
                    found.append(Push(here, refuse="this line gives a shell, named by a variable, commands that "
                                                   "name a push and that the hook cannot read: name the shell and its script plainly"))
                elif kind == "stdin" or names_push(line if text is None else text):
                    found.append(unread(here, named(words, state)))     # a shell fed by a pipe: its push unseen
                if pubs is not None and GH_PUBLISH.search(text if text is not None else line if seg.piped or depth else beside_gh(line)):
                    pubs.append(Publish(here, None, seg, line, flags, unread=True))
                continue
            outer, what = state.get("script"), named(words, state)
            if kind == "file":
                state["script"] = os.path.basename(payload)
            inside = pushes_in(text, here, depth + 1, state, what)
            state["script"] = outer
            if "named" in flags and not inside and names_push(" ".join(words)):
                inside = [unread(here, named(words, state))]        # handed to the script, which may run it
            found += inside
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
        if name == "gh" and pubs is not None:
            pubs.append(Publish(d, words, seg, line, flags))
        if name == "gh" and words[1:3] == ["pr", "create"] and not any(
                w in ("-H", "--head") or w.startswith(("--head=", "-H")) for w in words[3:]):
            found.append(after_change(Push(d, "", kind="gh pr create"), state))     # it may push the branch first
            continue
        if name in ("git", "git-push"):
            gd, configs, gmoves, sub, args = git_call(words, d)
            p = None
            if sub is not None and (re.search(r"[$`{}*?\[]", sub) or UNKNOWN in sub):
                p = Push(gd, refuse="a git subcommand the hook cannot read (a variable, a substitution, a wildcard), in "
                                    "%s: write it plainly" % named(words, state))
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
                found += pushes_in(shell_alias(gd, sub, configs, aliases), gd, depth + 1, state, named(words, state))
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
        elif name not in SAFE_COMMANDS and name != "gh" and words[0] != "rm" and script_on_path(d, words[0]):
            # GH-185: `rm` is a long script in a Claude session; its own words are still checked below
            text = read_script(d, script_on_path(d, words[0]))
            if text is not None and depth < 4:
                outer, what = state.get("script"), named(words, state)
                state["script"] = name
                found += pushes_in(text, d, depth + 1, state, what)
                state["script"] = outer
                continue
        elif name in SAFE_COMMANDS or (name == "gh" and words[1:3] != ["repo", "sync"]) or \
                read_only_sed(env, words, seg, state) or copy_keeps_name(words):
            continue
        if names_push(seg.text()):
            found.append(unread(d, named(words, state)))


def track_gh_repo(env, words):
    """GH_REPO set on the line (`GH_REPO=o/r` alone, `export GH_REPO=o/r`, `unset GH_REPO`): the target of the gh
    commands after it."""
    if not words and "GH_REPO" in env:
        SESSION["gh_repo"] = env["GH_REPO"]
    elif words and os.path.basename(words[0]) in ("export", "declare", "typeset", "readonly", "local"):
        for a in words[1:]:
            if a.startswith("GH_REPO="):
                SESSION["gh_repo"] = a.split("=", 1)[1]
    elif words and os.path.basename(words[0]) == "unset" and "GH_REPO" in words[1:]:
        SESSION["gh_repo"] = None


def after_change(p, state):
    if state["changed"]:
        p.refuse = ("this line changes the remotes or git's configuration before it pushes: make that change in one "
                    "command and push in the next, so that the guard reads where it goes")
    return p


def pushes_in(text, here, depth, state=None, what="a command"):
    if here is None and names_push(text):
        pubs = (state or {}).get("pubs")
        if pubs is not None and GH_PUBLISH.search(text):
            pubs.append(Publish(None, None, None, text, (), unread=True))
        return [unread(None, what)]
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

def python_env():
    """The environment for the Pythons the hook starts (the guard's analysis, the tools' installation): without the
    PYTHON* variables, which could load a planted module and silence them (GH-86)."""
    return {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}


def guard_tools():
    """The guard's pinned PyYAML and gitleaks (GH-69): installed once by install-tools.sh --gitleaks in the plugin's data
    directory, in a folder named after the pins (a change of them installs afresh), made aside and moved in place only
    once complete. Returns (interpreter, tools folder); the folder is None when gitleaks cannot be installed (offline,
    a computer with no pinned build): the caller refuses the push."""
    data = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(tempfile.gettempdir(), "garde-plugin")
    pins = hashlib.sha256()
    for name in ("tools.env", "requirements.txt", "install-tools.sh"):
        with open(os.path.join(ROOT, name), "rb") as f:
            pins.update(f.read())
    tools = os.path.join(data, "tools-" + pins.hexdigest()[:12])
    py = os.path.join(tools, "venv", "bin", "python")
    if os.path.exists(os.path.join(tools, ".complete")):
        return py, tools
    os.makedirs(data, exist_ok=True)
    work = tempfile.mkdtemp(dir=data, prefix="install-")
    try:
        subprocess.run(["bash", os.path.join(ROOT, "install-tools.sh"), work, "--gitleaks"], check=True,
                       capture_output=True, timeout=max(10, min(240, remaining() - 120)), env=python_env(), cwd=work)
        open(os.path.join(work, ".complete"), "w").close()
        shutil.rmtree(tools, ignore_errors=True)
        os.replace(work, tools)
        return py, tools
    except (subprocess.SubprocessError, OSError):
        shutil.rmtree(work, ignore_errors=True)
        try:
            import yaml  # noqa: F401
            return sys.executable, None
        except ImportError:
            raise RuntimeError("no Python with PyYAML for the guard (install-tools.sh --gitleaks failed)")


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
        # git splits a refspec at its last colon: a source may be <rev>:<path>, a file (GH-69).
        src = spec.lstrip("+").rsplit(":", 1)[0] if ":" in spec else spec.lstrip("+")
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
            if re.fullmatch(r"[0-9a-f]{40,64}", name) or git(d, "rev-parse", "-q", "--verify", name):
                # A tag of a file or a folder: gitleaks and the guard read commits only (GH-69).
                return None, ("`%s` names a file or a folder, not a commit: the guard and gitleaks read commits only; "
                              "tag a commit instead" % name)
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
    if p.kind == "unread" and (p.dir is None or not os.path.isdir(p.dir)):
        return ("a push, or a text that names one, in %s, that the hook cannot follow, and the folder it would run in"
                "%s. Write that folder, or the script, plainly; check a script's syntax with `bash -n` in a call of its "
                "own. Hiding the word, changing tools or going through another file is a way around the guard: if this "
                "sends nothing and cannot be written more plainly, stop and tell the owner" % (
                    p.what or "a command", " cannot be told (for example a variable, a substitution, a `popd` past "
                    "the line)" if p.dir is None else
                    ", %s, does not exist (yet, when this line makes it)" % p.dir))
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
    full = bool(tools and os.path.isdir(tools))       # the full pinned tools: gitleaks on the history, actionlint, zizmor
    py = None
    for repo, url in targets(p):
        base = server_base(p.dir, p.configs, url)
        if not base:
            return ("cannot read the default branch of %s on the server (%s), which the guard compares with: check "
                    "the network or the credentials, then push again" % (repo, url))
        heads, why = pushed_commits(p)
        if why:
            return why
        why = names_in_push(p, repo, base, heads)
        if why:
            return why
        rid = repo_id(repo)
        if py is None:
            py, own = guard_tools()
            tools = tools if full else own
        if tools is None:
            return ("gitleaks could not be installed for the guard (offline, or no pinned build for this computer), so "
                    "the commits of this push cannot be checked for secrets: retry once online; never push around "
                    "the guard")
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
                cmd = [py, "-E", "-s", os.path.join(ROOT, "garde.py"), "analyse", "--target", top, "--garde", tmp, "--base",
                       merge_base, "--head", head, "--repo", repo, "--repo-id", rid or "0"]
                cmd += ["--tools", tools] if full else ["--tools", tools, "--secrets-only"]
                limit = max(10, min(240, remaining() - 10))
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=limit, env=python_env())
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


# ---------------------------------------------------------------- 3. no private name in a public repository

LIST_FILE = "private-names.txt"
API = "https://api.github.com"
GH_PUBLISH = re.compile(r"(?<![\w./-])gh\b.*\b(?:pr|issue|release|api)\b", re.S)
GH_WRITES = {"pr": {"create", "new", "edit", "comment", "review", "close", "merge", "reopen"},
             "issue": {"create", "new", "edit", "comment", "close", "reopen"},
             "release": {"create", "new", "edit"}}
GH_TEXT = {"-t": "title", "--title": "title", "-b": "body", "--body": "body", "-n": "notes", "--notes": "notes",
           "-c": "comment", "--comment": "comment", "--subject": "subject"}
GH_FILE = {"-F", "--body-file", "--notes-file"}
API_VALUE = {"-X", "--method", "-H", "--header", "-f", "-F", "--field", "--raw-field", "--input", "-q", "--jq", "-t",
             "--template", "--cache", "--hostname", "-p", "--preview", "-R", "--repo"}
READ_VERBS = {"get", "list", "search", "read", "download", "fetch", "query", "check", "view", "show"}
WRITE_VERBS = {"create", "update", "add", "edit", "merge", "push", "close", "delete", "write", "submit", "reply", "fork",
               "assign", "reopen", "lock", "dismiss", "set", "post", "put", "patch", "upload", "transfer", "rename",
               "resolve", "remove", "mark", "run", "trigger", "cancel", "rerun", "comment", "publish", "approve"}
SESSION = {"cwd": None, "gh_repo": None}                      # the session's folder (main sets it): the list is looked for next to it too
_VISIBILITY = {}
_LISTS = {}


class Publish:
    """A `gh` command: its folder, words (options moved after the subcommand), segment, the text of the line it is
    in, the flags of its wrappers, and whether the hook could not read it."""

    def __init__(self, d, words, seg, line, flags, unread=False):
        self.dir, self.words, self.seg, self.line, self.flags, self.unread = d, words, seg, line, list(flags), unread
        self.gh_repo = SESSION.get("gh_repo")                     # GH_REPO exported earlier on the line, if any


class Names:
    """The entries of every private-names.txt found, numbered from 1 across the lists in the order they are read (the
    folders in name order, as tools/pret.sh of the kit reads them): an entry starting with `=` matches with its case
    (spaces after the `=` dropped), the others in any case, compared after Unicode case folding (`ß` and `ss` alike,
    as Oniguruma does in pret.sh); always as a whole word (no letter, digit or `_` just before or after it)."""

    def __init__(self):
        self.entries, self.lists, self.stale = [], 0, False     # (number, exact, pattern); lists read; a failed fetch
        self.exact = self.folded = None

    def add(self, text):
        self.lists += 1
        for line in text.splitlines():
            e = line.strip()
            if not e or e.startswith("#"):
                continue
            exact = e.startswith("=")
            lit = e[1:].lstrip() if exact else e.casefold()
            if not lit:
                continue
            self.entries.append((len(self.entries) + 1, exact, r"(?<!\w)%s(?!\w)" % re.escape(lit)))
        self.exact = re.compile("|".join(p for _, x, p in self.entries if x) or r"(?!)")
        self.folded = re.compile("|".join(p for _, x, p in self.entries if not x) or r"(?!)")

    def find(self, text):
        """"entry N of private-names.txt" for the lowest-numbered entry the text holds, or None (never the text)."""
        if not self.entries or not text:
            return None
        folded = text.casefold()
        if not self.exact.search(text) and not self.folded.search(folded):
            return None
        for number, exact, pat in self.entries:
            if re.search(pat, text if exact else folded):
                return "entry %d of %s" % (number, LIST_FILE)
        return None


def git_text(d, *args, timeout=60):
    """stdout of a git command, decoded leniently and not stripped; None when it fails."""
    try:
        r = subprocess.run(["git", "-C", d, "-c", "core.quotePath=false"] + list(args), capture_output=True,
                           timeout=timeout, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except (subprocess.TimeoutExpired, OSError):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def search_folders(dirs):
    """The folders whose subfolders may hold the list's clone: the parent of the clone each folder is in, or the
    folder itself and its parent when it is not in a clone."""
    out = []
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        top = git(d, "rev-parse", "--show-toplevel", timeout=10)
        for f in ([os.path.dirname(top)] if top else [d, os.path.dirname(d)]):
            f = os.path.realpath(f)
            if f not in out:
                out.append(f)
    return out


def fetch_quietly(c):
    """Fetches a clone's origin without asking anything (no prompt, ssh in batch mode), 20 s at most."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    try:
        r = subprocess.run(["git", "-C", c, "fetch", "--quiet", "origin"], capture_output=True, env=env,
                           timeout=max(1, min(20, remaining() - 60)))
    except (subprocess.TimeoutExpired, OSError):
        return False
    return r.returncode == 0


def private_names(dirs):
    """The private names of every sibling clone of an organization's repository whose default branch on the
    server tracks private-names.txt, never the working tree. The clones whose last fetch has the file are fetched
    first (read as last fetched when that fails); when none has it, every other clone of the organization is fetched,
    then looked at again."""
    folders = tuple(search_folders(dirs))
    if folders in _LISTS:
        return _LISTS[folders]
    clones, seen = [], set()
    for folder in folders:
        try:
            children = sorted(os.listdir(folder))
        except OSError:
            continue
        for child in children:
            c = os.path.realpath(os.path.join(folder, child))
            if c in seen or not os.path.exists(os.path.join(c, ".git")):
                continue
            seen.add(c)
            url = git(c, "config", "--get", "remote.origin.url", timeout=10)
            if url and org_repository(url):
                clones.append(c)

    def ref(c):
        head = git(c, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", timeout=10) or ""
        return head if head.startswith("refs/remotes/origin/") else "refs/remotes/origin/main"

    def tracks(c):
        return git(c, "cat-file", "-e", "%s:%s" % (ref(c), LIST_FILE), timeout=10) is not None

    names = Names()
    holders = [c for c in clones if tracks(c)]
    if holders:
        for c in holders:
            if not fetch_quietly(c):
                names.stale = True
    else:
        for c in clones:
            fetch_quietly(c)
        holders = [c for c in clones if tracks(c)]
    for c in holders:
        text = git_text(c, "cat-file", "blob", "%s:%s" % (ref(c), LIST_FILE), timeout=10)
        if text is not None:
            names.add(text)
    _LISTS[folders] = names
    return names


def github_token():
    if not shutil.which("gh"):
        return None
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=5)
    except (subprocess.SubprocessError, OSError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def visibility(repo):
    """"public", "private" or "unknown" (treated as public) for owner/name, read once per run from GitHub's API
    (with the token of `gh auth token` when there is one): a repository the API does not show (404) is private.
    GARDE_GITHUB_API replaces the API's address (a test seam: the tests serve the answers locally)."""
    if repo in _VISIBILITY:
        return _VISIBILITY[repo]
    import urllib.error
    import urllib.request
    owner, _, name = repo.partition("/")
    api = os.environ.get("GARDE_GITHUB_API") or API
    result = "unknown"
    if name and name != "?":
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "garde-hook"}
        token = github_token() if api == API else None              # the token goes to GitHub only
        if token:
            headers["Authorization"] = "Bearer " + token
        url = "%s/repos/%s/%s" % (api.rstrip("/"), urllib.parse.quote(owner), urllib.parse.quote(name))
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers),
                                        timeout=max(1, min(10, remaining() - 60))) as r:
                data = json.loads(r.read().decode("utf-8"))
            if data.get("visibility") == "public" or data.get("private") is False:
                result = "public"
            elif data.get("visibility") in ("private", "internal") or data.get("private") is True:
                result = "private"
        except urllib.error.HTTPError as e:
            result = "private" if e.code == 404 else "unknown"
        except (OSError, ValueError, AttributeError):
            result = "unknown"
    _VISIBILITY[repo] = result
    return result


def withheld(names, text):
    """A place named in a reason (a path, a file, a key), unless it holds an entry itself."""
    return "a name withheld (it holds an entry)" if names.find(text) else text


def name_denial(names, repo, vis, where):
    note = " (its visibility could not be read: treated as public)" if vis == "unknown" else ""
    stale = (" (the list could not be fetched: read as last fetched)" if names.stale else "")
    return ("a private name (%s) in %s, which goes to %s, a public repository of the organization%s: take it out "
            "(rewrite the text, amend or rebase the commit, rename the branch); a private name is never published%s"
            % (where[0], where[1], repo, note, stale))


def no_list(repo, vis, dirs):
    what = "is public" if vis == "public" else "may be public (its visibility could not be read)"
    return ("%s %s and no %s was found next to this clone: clone the organization's repository that holds %s next "
            "to it (in %s), then retry" % (repo, what, LIST_FILE, LIST_FILE, " or ".join(search_folders(dirs)) or
                                           "the parent folder"))


def checked_names(repo, dirs, vis=None):
    """(Names, visibility, reason to deny) for a target: Names None when the target is private."""
    vis = vis or visibility(repo)
    if vis == "private":
        return None, vis, None
    names = private_names(dirs)
    if not names.lists:
        return None, vis, no_list(repo, vis, dirs)
    return names, vis, None


def pushed_ref_names(p, heads=()):
    """(kind, name) of the branches and tags a push writes on the server (with --follow-tags or push.followTags, the
    annotated tags that point into the pushed commits too); a deletion (`:branch`) writes none."""
    d, out = p.dir, []

    def refs(prefix):
        return (git(d, "for-each-ref", "--format=%(refname)", prefix) or "").split()

    def add(ref):
        if ref.startswith("refs/tags/"):
            out.append(("tag name", ref[10:]))
        elif ref.startswith("refs/heads/"):
            out.append(("branch name", ref[11:]))
        elif ref == "HEAD" or not ref:
            cur = git(d, "symbolic-ref", "-q", "HEAD")
            if cur:
                add(cur)
        elif not ref.startswith("refs/"):
            is_tag = git(d, "show-ref", "-q", "--verify", "refs/tags/" + ref) is not None and \
                git(d, "show-ref", "-q", "--verify", "refs/heads/" + ref) is None
            out.append(("tag name" if is_tag else "branch name", ref))
        else:
            out.append(("branch name", ref))

    if p.every_branch:
        for r in refs("refs/heads/"):
            add(r)
    if p.tags:
        for r in refs("refs/tags/"):
            add(r)
    for spec in p.refspecs:
        s = spec.lstrip("+")
        if "$" in s or "`" in s or s == ":" or "*" in s:
            for r in refs("refs/heads/") + (refs("refs/tags/") if s.startswith("refs/tags/") else []):
                add(r)
            continue
        if ":" in s and not s.rsplit(":", 1)[0]:
            continue                                                # an empty source: a deletion
        dst = s.rsplit(":", 1)[1] if ":" in s else s
        if dst:
            add(dst)
    if not p.refspecs and not (p.every_branch or p.tags):
        add("HEAD")
        cur = git(d, "symbolic-ref", "-q", "--short", "HEAD")
        merge = git(d, "config", "--get", "branch.%s.merge" % cur) if cur else None
        if merge:
            add(merge)
    follow = (git(d, "config", "--bool", "--get", "push.followTags", configs=p.configs) or "") == "true"
    if p.follow_tags or follow:
        for head in heads:
            for line in (git(d, "for-each-ref", "--merged=" + head, "--format=%(objecttype) %(refname)",
                             "refs/tags/") or "").splitlines():
                kind, _, ref = line.partition(" ")
                if kind == "tag":
                    add(ref)
    return list(dict.fromkeys(out))


def added_lines(d, base, head):
    """{path: its added lines} of the changes from base to head."""
    out = git_text(d, "diff", "--no-color", "--no-ext-diff", "--no-textconv", "-U0", "-M", base, head,
                   timeout=max(10, min(120, remaining() - 30)))
    if out is None:
        return None
    files, path, lines, i = {}, None, out.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.startswith("diff --git "):
            path = None
        elif line.startswith("+++ ") and path is None:
            p = line[4:]
            if p.startswith('"') and p.endswith('"'):
                import codecs
                p = codecs.escape_decode(p[1:-1].encode("utf-8"))[0].decode("utf-8", "replace")
            path = p[2:] if p.startswith("b/") else p
        elif line.startswith("@@ "):
            m = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)
            minus = int(m.group(1)) if m and m.group(1) is not None else 1
            plus = int(m.group(2)) if m and m.group(2) is not None else 1
            while (minus > 0 or plus > 0) and i < len(lines):
                h = lines[i]
                i += 1
                if h.startswith("\\"):
                    continue
                if h.startswith("-"):
                    minus -= 1
                elif h.startswith("+"):
                    plus -= 1
                    files.setdefault(path or "?", []).append(h[1:])
                else:
                    minus, plus = minus - 1, plus - 1
    return files


def names_in_push(p, repo, base, heads):
    """The reason to deny a push to a public repository that publishes a private name: a commit message, an added
    line or path, a branch or tag name; None otherwise."""
    names, vis, why = checked_names(repo, [p.dir, SESSION["cwd"]])
    if why or names is None:
        return why
    for kind, ref in pushed_ref_names(p, heads):
        label = names.find(ref)
        if label:
            return name_denial(names, repo, vis, (label, "a pushed " + kind))
    for head in heads:
        mb = git(p.dir, "merge-base", base, head)
        if not mb or mb == head:
            continue
        log = git_text(p.dir, "log", "-z", "--format=%H%n%B", "%s..%s" % (mb, head))
        if log is None:
            return "cannot read the commits of %s to check them for private names" % head[:12]
        for rec in log.split("\0"):
            sha, _, msg = rec.strip("\n").partition("\n")
            label = names.find(msg)
            if label:
                return name_denial(names, repo, vis, (label, "the message of commit %s" % sha[:12]))
        status = git_text(p.dir, "diff", "--name-status", "-z", "-M", "--no-ext-diff", mb, head)
        if status is None:
            return "cannot read the changes of %s to check them for private names" % head[:12]
        tokens, k = status.split("\0"), 0
        while k < len(tokens) and tokens[k]:
            st = tokens[k]
            n = 2 if st[:1] in "RC" else 1
            new = tokens[k + n] if k + n < len(tokens) else ""
            if st[:1] in "ARC":
                label = names.find(new)
                if label:
                    return name_denial(names, repo, vis, (label, "a path added by commits up to %s" % head[:12]))
            k += n + 1
        files = added_lines(p.dir, mb, head)
        if files is None:
            return "cannot read the changes of %s to check them for private names" % head[:12]
        for path, lines in files.items():
            label = names.find("\n".join(lines))
            if label:
                return name_denial(names, repo, vis, (label, "an added line in %s (commits up to %s)" % (
                    withheld(names, path), head[:12])))
    return None


def read_text(here, path):
    full = resolve(here, path)
    if full is None or not os.path.isfile(full):
        return None
    try:
        if os.path.getsize(full) > 1048576:
            return None
        with open(full, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def remote_repositories(d):
    """The organization's repositories among the remotes of the clone `d` is in (gh picks one of them)."""
    if not d or not os.path.isdir(d):
        return []
    out = []
    for r in (git(d, "remote", timeout=10) or "").split():
        url = git(d, "config", "--get", "remote.%s.url" % r, timeout=10)
        name = org_repository(url) if url else None
        if name and name not in out:
            out.append(name)
    return out


def gh_publication(pub):
    """(target repositories, [(place, text)], reason the text cannot be read) of a gh command that writes to a
    repository; None when it writes nothing (or not to a repository of the organization)."""
    w = pub.words
    if pub.unread:
        return remote_repositories(pub.dir or SESSION["cwd"]), [], "a command the hook cannot read"
    if len(w) < 2:
        return None
    seg, d, items, files, repo_flag, stdin_users = pub.seg, pub.dir, [], [], None, []
    if w[1] == "api":
        args, method, path, fields = w[2:], None, None, False
        i = 0
        while i < len(args):
            a = args[i]
            val = args[i + 1] if i + 1 < len(args) else ""
            long_eq = a.split("=", 1) if a.startswith("--") and "=" in a else None
            if long_eq:
                a, val = long_eq[0], long_eq[1]
            elif a[:2] in ("-X", "-f", "-F", "-R") and len(a) > 2:
                a, val = a[:2], a[2:]
            elif a in API_VALUE:
                i += 1
            i += 1
            if a in ("-X", "--method"):
                method = val.upper()
            elif a in ("-R", "--repo"):
                repo_flag = val
            elif a in ("-f", "--raw-field"):
                fields = True
                k, _, v = val.partition("=")
                items.append(("the field %s" % k, v))
            elif a in ("-F", "--field"):
                fields = True
                k, _, v = val.partition("=")
                if v.startswith("@"):
                    files.append(("the field %s" % k, v[1:]))
                else:
                    items.append(("the field %s" % k, v))
            elif a == "--input":
                fields = True
                files.append(("the input", val))
            elif not a.startswith("-") and path is None and (long_eq is None):
                path = a
        if (method or ("POST" if fields else "GET")) == "GET":
            return None
        p = re.sub(r"^https?://[^/]+/", "", path or "").lstrip("/")
        m = re.match(r"repos/([^/]+)/([^/?#]+)", p)
        if m and "{" not in m.group(0):
            if m.group(1).lower() != ORG.lower():
                return None
            repos = ["%s/%s" % (ORG, m.group(2))]
        elif p.startswith("graphql") and not re.search(r"\bmutation\b", seg_text(seg)):
            return None
        elif p.startswith(("graphql", "repositories/")):
            repos = ["%s/?" % ORG]                                   # the target is not in the path: unknown
        elif p.startswith("repos/"):
            repos = gh_default_target(pub) or (["%s/?" % ORG] if re.search(ORG, seg_text(seg), re.I) else [])
        else:
            return None
    elif len(w) > 2 and w[1] in GH_WRITES and w[2] in GH_WRITES[w[1]]:
        args, i = w[3:], 0
        while i < len(args):
            a = args[i]
            val = args[i + 1] if i + 1 < len(args) else ""
            if a.startswith("--") and "=" in a:
                a, val = a.split("=", 1)
            elif a[:2] in ("-R", "-F", "-t", "-b", "-n", "-c") and len(a) > 2 and not a.startswith("--"):
                a, val = a[:2], a[2:]                                # -Ro/r, -bText: the value glued
            elif a in GH_TEXT or a in GH_FILE or a in ("-R", "--repo"):
                i += 1
            i += 1
            if a in GH_TEXT:
                items.append(("the " + GH_TEXT[a], val))
            elif a in GH_FILE:
                files.append(("a file given by " + a, val))
            elif a in ("-R", "--repo"):
                repo_flag = val
        urls = [org_repository(u.group(1)) for x in w
                for u in [re.search(r"github\.com[/:]([^/\s]+/[^/\s]+)/(?:pull|issues|releases)\b", x)] if u]
        if repo_flag is not None:
            r = org_repository(repo_flag)
            repos = [r] if r else []
        elif urls:
            repos = [r for r in urls if r]
        else:
            repos = gh_default_target(pub)
    else:
        return None
    if repo_flag is not None and w[1] == "api" and not repos:
        return None
    if not repos:
        return None
    stdin = None
    if seg is not None:
        parts = list(seg.heredocs) + list(seg.herestrings)
        for f in seg.inputs:
            t = read_text(d, f)
            if t is None:
                return repos, [], "the file %s given on standard input" % f
            parts.append(t)
        stdin = "\n".join(parts) if (seg.heredocs or seg.herestrings or seg.inputs) else None
        for s in (x for sub in seg.subs for x in all_segments(sub)):  # $(cat file), $(< file)
            _, sw = command(s.words)
            sources = list(s.inputs) + ([x for x in sw[1:] if not x.startswith("-")] if sw[:1] == ["cat"] else [])
            for f in sources:
                t = read_text(d, f)
                if t is None:
                    return repos, [], "the file %s read by a substitution" % f
                items.append(("the file %s" % f, t))
    for place, f in files:
        if f == "-":
            if stdin is None:
                return repos, [], "the standard input of %s (a pipe or a variable)" % place
            items.append((place + " (standard input)", stdin))
            continue
        t = read_text(d, f)
        if t is None:
            return repos, [], "%s, %s" % (place, f)
        items.append(("%s, %s" % (place, f), t))
    if "fanout" in pub.flags:
        return repos, [], "arguments given by xargs or parallel"
    if stdin is not None:
        items.append(("the standard input", stdin))
    items.append(("the command", seg_text(seg)))                    # this gh command only, not the rest of the line
    return repos, items, None


def seg_text(seg):
    """The words, heredocs and here-strings of a command and of its substitutions."""
    if seg is None:
        return ""
    parts = [" ".join(seg.words)] + list(seg.heredocs) + list(seg.herestrings)
    for sub in seg.subs:
        parts += [seg_text(x) for x in sub]
    return "\n".join(parts)


def gh_default_target(pub):
    """The repository a gh command goes to without -R or a URL: GH_REPO (set before the command, exported earlier on
    the line, or in the hook's environment), else the organization's repositories among the clone's remotes."""
    inline = [w.split("=", 1)[1] for w in (pub.seg.words if pub.seg else []) if w.startswith("GH_REPO=")]
    value = inline[-1] if inline else pub.gh_repo if pub.gh_repo is not None else os.environ.get("GH_REPO")
    if value:
        if "$" in value or UNKNOWN in value or "`" in value:
            return ["%s/?" % ORG]
        r = org_repository(value)
        return [r] if r else []
    return remote_repositories(pub.dir or SESSION["cwd"])


def names_in_publication(pub):
    """The reason to deny a gh command that publishes a private name to a public repository, or None."""
    found = gh_publication(pub)
    if not found:
        return None
    repos, items, unreadable = found
    for repo in repos:
        names, vis, why = checked_names(repo, [pub.dir, SESSION["cwd"]])
        if why:
            return why
        if names is None:
            continue
        if unreadable:
            return ("cannot read the text this command publishes to %s, a public repository of the organization%s "
                    "(%s): give it inline, in a heredoc or in a file named plainly" % (
                        repo, " (visibility unknown: treated as public)" if vis == "unknown" else "",
                        withheld(names, unreadable)))
        for place, text in items:
            label = names.find(text)
            if label:
                return name_denial(names, repo, vis, (label, withheld(names, place)))
    return None


def names_in_tool(tool, tool_input):
    """The reason to deny a GitHub MCP tool call that writes a private name to a public repository, or None."""
    short = tool.split("__")[-1]
    words = {w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", short)}
    if not isinstance(tool_input, dict) or (words & READ_VERBS and not words & WRITE_VERBS):
        return None                                                 # a read (get_x, pull_request_read); unknown: checked
    owner = tool_input.get("owner") or tool_input.get("organization") or tool_input.get("org")
    repo = tool_input.get("repo") or tool_input.get("repository") or tool_input.get("name")
    if isinstance(repo, str) and "/" in repo:
        owner, repo = repo.split("/", 1)
    if not isinstance(owner, str) or owner.lower() != ORG.lower():
        return None
    target = "%s/%s" % (ORG, repo if isinstance(repo, str) and repo else "?")
    creates = "create" in words and words & {"repository", "repo"}
    if creates and tool_input.get("private") is True:
        return None                                                 # a private repository being created
    names, vis, why = checked_names(target, [SESSION["cwd"]], "public" if creates else None)
    if why or names is None:
        return why

    def strings(v, key):
        if isinstance(v, str):
            yield key, v
        elif isinstance(v, dict):
            for k, x in v.items():
                for item in strings(x, "%s.%s" % (key, k) if key else str(k)):
                    yield item
        elif isinstance(v, list):
            for n, x in enumerate(v):
                for item in strings(x, "%s[%d]" % (key, n)):
                    yield item

    for key, text in strings(tool_input, ""):
        label = names.find(text)
        if label:
            return name_denial(names, target, vis, (label, "the tool input field %s" % withheld(names, key)))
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
                "page gives once the owner has signed it (post it unchanged); there is no typed fallback")
    return None


def main():
    ev = json.load(sys.stdin)
    tool, tool_input = ev.get("tool_name", ""), ev.get("tool_input") or {}
    cwd = ev.get("cwd") or os.getcwd()
    SESSION["cwd"] = cwd
    why = unsigned_approval(tool, tool_input)
    if why:
        return deny(why)
    if tool in SHELL_TOOLS:
        pubs = []
        for p in pushes(str(tool_input.get("command", "")), cwd, pubs=pubs):
            why = guard_before_push(p)
            if why:
                return deny(why)
        for pub in pubs:
            why = names_in_publication(pub)
            if why:
                return deny(why)
    elif tool.startswith("mcp__") and re.search("github", tool, re.I):
        why = names_in_tool(tool, tool_input)
        if why:
            return deny(why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
