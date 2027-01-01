#!/usr/bin/env python3
"""Puts the starter kit in a repository: the files of the last published version of the kit, the right folder over
them, the right form of CLAUDE.md, and what a machine knows filled in. It then names what is left to write. It reads
this clone only: no network, nothing created on GitHub (the owner does that, README.md), nothing committed.

Usage: kit/new-repo.py private|public <folder> --name <repository> --summary <text> [--image] [--guide]
                       [public only: --speaks english|french --license MIT|none|other]
       kit/new-repo.py companion <folder> --name <public product> --product-version vX.Y.Z [--summary <text>]
       kit/new-repo.py --check private|public|companion <folder>
The folder is a clone of the new repository, or an existing project: a file already there is never replaced, except the
README GitHub writes at the creation (its title, then the summary); one that differs from the kit's is named, and a
session merges the two.
--check names what is left to write in a folder, what it lacks of the published kit (a file, a rule of .gitignore or
.npmrc, a setting, the shared programs, the shared checks, the guard's block), and the notes a public one must not hold.
It is the first look, not the last: `check` judges the pull request.

Environment: ORG (default bowler-hats).
Exit codes: 0 nothing left to write; 1 failure, nothing written; 2 usage; 3 something is left to write or to merge.
"""

import argparse
import datetime
import io
import json
import os
import re
import subprocess
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORG = os.environ.get("ORG", "bowler-hats")
HOLE = re.compile(r"<[^<>\n]{1,200}>")

# Every `<...>` of the kit is in one of these three lists (kit/tests/test_new_repo.py fails on one that is not).
# 1. What this script fills.
FILLED = {"<repository name>", "<nom du dépôt>", "<nom du produit>", "<owner>", "<image name>",
          "<commit of bowler-hats/.github>", "<its version tag>", "<year>", "<holder>"}
# 2. What a session writes.
LEFT = {"<One sentence: what this repository is and what it delivers (site, image, installed script, library, nothing).>",
        # README.md, in English (template/) and in French (french/)
        "<What it is, in one or two sentences.>", "<One picture of the product at work, or an example of what it gives.>",
        "<The need it answers, and what one did without it.>",
        "<A thing one can do with it, linked to its page of the user guide.>",
        "<What it needs, in one line; then the simplest way, as commands to copy, and the first thing to do with it.>",
        "<Each other way that really works: without Docker, building it yourself, by hand. Take this block out when there is none.>",
        "<how to get the next version>",
        "<Only what would surprise: what it sends outside, what it costs, what it does not do.>",
        "<Two or three sentences, the folders worth opening, the command that runs the tests.>",
        "<User guide: the link to its folder, by what one wants to do. Take this line out when there is nothing to use.>",
        "<License, with its link. Take it out when there is none.>",
        "<Ce que c'est, en une ou deux phrases.>", "<Une image de ce qu'on voit, ou un exemple de ce qu'on obtient.>",
        "<Le besoin, et comment on faisait avant.>",
        "<Une chose qu'on peut faire, avec un lien vers sa page du mode d'emploi.>",
        "<Où c'est (adresse, appareil), ou ce qu'il faut, puis le chemin le plus simple et la première chose à faire.>",
        "<Chaque autre façon qui marche vraiment : sans Docker, en construisant l'image, à la main. Retirer ce bloc s'il n'y en a pas.>",
        "<comment arrive la version suivante>",
        "<Seulement ce qui peut surprendre : ce qu'il envoie dehors, ce qu'il coûte, ce qu'il ne fait pas.>",
        "<Deux ou trois phrases, les dossiers à ouvrir, la commande des essais.>",
        "<Mode d'emploi : le lien vers son dossier, par ce qu'on veut faire. Retirer cette ligne s'il n'y a rien à utiliser.>",
        "<Licence, avec son lien. À retirer s'il n'y en a pas.>",
        # the user guide (guide/), its first page and the model of the others
        "<One sentence: how one speaks to the tool.>", "<a goal, in the user's words>", "<its-page.md>",
        "<the sentence, the button or the command>", "<A diagram of the path, five or six steps at most.>",
        "<A short made-up story: what one does, what one sees, what one gets.>", "<A goal>",
        "<One or two sentences: what one gets.>", "<A numbered picture, when the screen is easier to see than to read.>",
        "<the part of the screen that has this number>", "<A gesture, or a question>",
        "<The steps, in order. An example and its result. What may surprise.>",
        "<Une phrase : comment on s'adresse à l'outil. À qui demander si la réponse n'est pas ici.>",
        "<un but, dans les mots de celui qui utilise>", "<sa-page.md>", "<la phrase, le bouton ou la commande>",
        "<Un schéma du parcours, cinq ou six étapes au plus.>",
        "<Une petite histoire inventée, qui se lit d'une traite : ce qu'on fait, ce qu'on voit, ce qu'on obtient.>",
        "<Un but>", "<Une ou deux phrases : ce qu'on obtient.>",
        "<Une capture, avec des numéros, quand l'écran se comprend mieux en le voyant.>",
        "<la partie de l'écran qui porte ce numéro>", "<Un geste, ou une question>",
        "<Les étapes, dans l'ordre. Un exemple et son résultat. Ce qui peut surprendre.>",
        "<this repository's rendering, which writes docker-compose.yml and env.example in deploy-files/>",
        "<this repository's checks>", "<the commands of this repository's check>",
        "<Ce qu'est le dépôt, ce qu'il livre et où.>", "<Sujet en mots qui le font trouver>", "<chemin depuis la racine>",
        "<JJ/MM>", "<JJ/MM/AAAA>", "<Décision, avec sa date et qui l'a prise.>",
        "<Piège vécu, avec sa source et sa date.>", "<, skills du domaine du produit>"}
# 3. What stays as it is: the form of a command, of an address or of a line, told to whoever reads the file.
KEPT = {"<!-- garde -->", "<!-- /garde -->", "<ID>", "<title>", "<body file>", "<sha>", "<name>", "<repository id>",
        "<number>", "<full head sha>", "<repo>", "<job id>", "<skills folder>", "<dossier des skills>",
        "<details>", "</details>", "<summary>", "</summary>", "<b>", "</b>", "<secondes depuis 1970>", "<!-- Handover notes of a public product, kept in French on purpose. -->"}
SUMMARY = ("<One sentence: what this repository is and what it delivers (site, image, installed script, library, nothing).>",
           "<What it is, in one or two sentences.>", "<Ce que c'est, en une ou deux phrases.>", "<Ce qu'est le dépôt, ce qu'il livre et où.>")
# Programs whose own help holds such marks.
PROGRAMS = {"tools/pret.sh", "tools/changie.sh"}


def die(text, code=1):
    print("new-repo: " + text, file=sys.stderr)
    sys.exit(code)


def git(*args):
    p = subprocess.run(["git", "-C", ROOT, *args], capture_output=True)
    if p.returncode:
        die("git %s: %s" % (" ".join(args), p.stderr.decode().strip()))
    return p.stdout


def published():
    """The last published version of the kit and its commit: what a repository pins, and what the control compares to."""
    tags = git("tag", "--merged", "HEAD", "--sort=-version:refname").decode().split()
    tags = [t for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        opened = re.search(r"(?m)^## (v\d+\.\d+\.\d+) ", f.read())
    if not tags or not opened or tags[0] != opened.group(1):
        die("this clone lacks the tag of the version its CHANGELOG.md opens on: git fetch --tags origin (with --unshallow in a shallow clone)")
    return tags[0], git("rev-list", "-n1", tags[0]).decode().strip()


def kit_files(tag, *folders):
    """The files of these folders of the kit at that version, the later folder over the earlier: path -> (bytes, mode)."""
    files = {}
    with tarfile.open(fileobj=io.BytesIO(git("archive", tag, "kit"))) as tar:
        members = [m for m in tar.getmembers() if m.isfile()]
        for folder in folders:
            prefix = "kit/" + folder + "/"
            found = [m for m in members if m.name.startswith(prefix)]
            if not found:
                die("%s holds no kit/%s" % (tag, folder))
            for m in found:
                files[m.name[len(prefix):]] = (tar.extractfile(m).read(), 0o755 if m.mode & 0o100 else 0o644)
    return files


def one(text, pattern, new):
    """Replaces the one place that matches; the kit has changed under this script when there is none, or several."""
    text, n = re.subn("(?m)" + pattern, lambda m: new, text)
    if n != 1:
        die("CLAUDE.md of the kit: %d places match %r, one expected" % (n, pattern))
    return text


def instructions(text, kind, french):
    """CLAUDE.md in the form its own comment tells: private, public, or public for people who speak French."""
    text = one(text, r"^<!-- Public repository: keep .*-->\n", "")
    if kind == "private":
        text = one(text, r"^This repository is public: .*$",
                   "Private repository: everything in French, except code and comments, in English.")
        text = one(text, r"^Language case: .*\n\n", "")
        text = one(text, r"^- Language: .*\n", "")
        return one(text, r"^- Handover \(public repository\): .*\n", "").replace("- Handover (private repository):", "- Handover:")
    text = one(text, r"^- Handover \(private repository\): .*\n", "").replace("- Handover (public repository):", "- Handover:")
    if french:
        text = one(text, r"^Language case: .*$", "Language case: francophone")
        text = one(text, r"^- Language: .*$", "- Language: everything in French (titles, commit messages, pull request "
                   "bodies, CHANGELOG, texts), except new code and its comments, in English.")
    return text


def assemble(a):
    tag, commit = published()
    today = datetime.date.today()
    name = a.name + "-dev" if a.kind == "companion" else a.name
    if a.kind == "companion":
        files = kit_files(tag, "companion")
        files.update({"dev/" + p: v for p, v in kit_files(tag, "template/dev").items()})
    else:
        over = (["image/" + a.kind] if a.image else ["private"] if a.kind == "private" else [])
        french = a.kind == "private" or a.speaks == "french"  # who uses a private repository speaks French
        files = kit_files(tag, "template", *over, *(["french"] if french else []))
        if a.guide:  # its first page; page.md is the model of the others, copied when one is needed
            files["guide/README.md"] = kit_files(tag, "guide/" + ("french" if french else "english"))["README.md"]
            if a.kind == "public":  # its site, at the repository's own address, linked under the README's first sentence
                files.update(kit_files(tag, "guide/workflow"))
                data, mode = files["README.md"]
                line = "[**%s**](https://%s.github.io/%s/)" % ("Mode d'emploi" if french else "User guide", ORG.lower(), a.name)
                text, n = re.subn(r"(?m)^\*\*<[^<>\n]*>\*\*$", lambda m: m.group(0) + "\n\n" + line, data.decode("utf-8"), count=1)
                if n != 1:
                    die("README.md of the kit: no first sentence in bold")
                files["README.md"] = (text.encode("utf-8"), mode)
        if a.kind == "public":
            files = {p: v for p, v in files.items() if not p.startswith("dev/") and p != "passation.conf"}
        if a.license == "MIT":
            files["LICENSE"] = kit_files(tag, "licenses")["MIT"]
    fill = {"<repository name>": name, "<nom du dépôt>": name, "<nom du produit>": a.name, "<owner>": ORG,
            "<image name>": a.name.lower(), "<commit of bowler-hats/.github>": commit, "<its version tag>": tag,
            "<year>": str(today.year), "<holder>": "Bowler Hats"}
    if a.summary:
        fill.update(dict.fromkeys(SUMMARY, a.summary))
    header = "À jour du %s." % today.strftime("%d/%m/%Y")
    if a.kind == "companion":
        header = "À jour de l'étiquette **%s** (%s)." % (a.product_version, today.strftime("%d/%m/%Y"))
    out = {}
    for path, (data, mode) in files.items():
        if path not in PROGRAMS:
            text = data.decode("utf-8")
            if path == "CLAUDE.md" and a.kind != "companion":
                text = instructions(text, a.kind, a.speaks == "french")
            before, guard, block = text.partition("<!-- garde -->")  # the guard's block is copied word for word
            if path == "CLAUDE.md" and a.kind == "companion":  # there, <owner>/<repo> is the form of a command
                before = before.replace("<owner>/<repo>", "\0")
            before = before.replace("À jour du <JJ/MM/AAAA>.", header)
            before = HOLE.sub(lambda m: fill.get(m.group(0), m.group(0)), before).replace("\0", "<owner>/<repo>")
            data = (before + guard + block).encode("utf-8")
        out[path] = (data, mode)
    return out, tag


def born(path, data, name, summary):
    """The README GitHub writes at the creation: the title, then the description when there is one, and nothing else."""
    lines = [x.strip() for x in data.decode("utf-8", "replace").splitlines() if x.strip()]
    return path == "README.md" and lines in (["# " + name], ["# " + name, (summary or "").strip()])


def place(folder, files, name, summary):
    """Writes what is missing. Returns the files that were there with another content."""
    for path in files:  # a link on the way would send the kit elsewhere
        where = folder
        for part in path.split("/")[:-1]:
            where = os.path.join(where, part)
            if os.path.islink(where) or (os.path.lexists(where) and not os.path.isdir(where)):
                die("%s is in the way: not a folder" % where)
        if os.path.isdir(os.path.join(folder, path)):
            die("%s is in the way: a folder" % os.path.join(folder, path))
    differ = []
    for path, (data, mode) in sorted(files.items()):
        target = os.path.join(folder, path)
        if os.path.lexists(target):
            if os.path.islink(target):
                differ.append(path)
                continue
            with open(target, "rb") as f:
                there = f.read()
            if there != data and not born(path, there, name, summary):
                differ.append(path)
                continue
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)
        os.chmod(target, mode)
    return differ


def holds(there, kit):
    """Whether these settings keep every one of the kit's: they may only add."""
    if isinstance(kit, dict):
        return isinstance(there, dict) and all(k in there and holds(there[k], v) for k, v in kit.items())
    if isinstance(kit, list):
        return isinstance(there, list) and all(x in there for x in kit)
    return there == kit


def settings(data):
    try:
        return json.loads(data)
    except ValueError:
        return None


def lacking(kind, folder):
    """What a finished folder lacks of the published kit, for the merges a session made by hand."""
    def read(path):
        try:
            with open(os.path.join(folder, path), "rb") as f:
                return f.read()
        except OSError:  # absent, a folder, or a link that leads nowhere
            return None
    tag, _ = published()
    companion, public = kind == "companion", kind == "public"
    kit = kit_files(tag, "companion" if companion else "template")
    found = []
    # without-versions.py takes these out of a repository that delivers nothing, and says so there.
    versions = not re.search(rb"(?m)^NOT_DELIVERED='\.'$", read("tools/pret.conf") or b"")
    folder_of = os.path.join(folder, ".github", "workflows")
    workflows = {".github/workflows/" + n: read(".github/workflows/" + n) or b"" for n in
                 (sorted(os.listdir(folder_of)) if os.path.isdir(folder_of) else [])}
    workflows = {p: re.sub(rb"(?m)(^|\s)#.*$", b"", text) for p, text in workflows.items()}  # what runs, not what is said of it
    def called(name):
        return any(b"/" + name + b".yml@" in text for text in workflows.values())
    if not versions:
        gone = re.compile(r"\.changie\.yaml$|\.changes(/|$)|CHANGELOG\.md$|tools/changie\.sh$|\.github/workflows/release\.yml$")
        kit = {p: v for p, v in kit.items() if not gone.match(p)}
        found += ["to remove: %s (tools/pret.conf says that nothing here takes a version)" % p for p in
                  (".changes", ".changie.yaml", ".github/workflows/release.yml", "CHANGELOG.md", "tools/changie.sh")
                  if os.path.lexists(os.path.join(folder, p))]
        found += ["to merge: %s.yml is called, but tools/pret.conf says that nothing here takes a version" % n.decode()
                  for n in (b"version-check", b"image-build", b"image") if called(n)]
    if public:  # its notes are in its companion; code may live under dev/
        kit = {p: v for p, v in kit.items() if not p.startswith("dev/") and p != "passation.conf"}
        notes = sorted(os.path.relpath(os.path.join(b, n), folder) for b, _, names in os.walk(os.path.join(folder, "dev"))
                       for n in names if n.lower().endswith((".md", ".markdown")) and n.lower() != "readme.md"
                       and "node_modules" not in b.split(os.sep))
        found += ["to remove: %s (maintainers' notes: they live in the private companion)" % p
                  for p in notes + ["passation.conf"] if os.path.lexists(os.path.join(folder, p))]
        if not re.search(rb"(?m)^Language case: ", read("CLAUDE.md") or b""):
            found.append("to merge: CLAUDE.md is not a public repository's (no `Language case:` line)")
        found += ["to merge: %s is a private repository's (it uses the organization's runner)" % p for p, text in workflows.items()
                  if re.search(rb"/runner-choice\.yml@|RUNNER_STATUS_TOKEN|self-hosted", text)]
    if public and not called(b"guide-site") and not any(b"/deploy-pages@" in text for text in workflows.values()):
        if any(os.path.basename(b) == "guide" and "README.md" in names for b, _, names in os.walk(folder)
               if not {".git", "node_modules"} & set(b.split(os.sep))):
            found.append("to add: .github/workflows/guide.yml (the site of its guide: kit/guide/workflow/)")
    if b"/image.yml@" in workflows.get(".github/workflows/release.yml", b"") and ".github/workflows/scan.yml" not in workflows:
        found.append("to add: .github/workflows/scan.yml")
    for path, (data, _) in sorted(kit.items()):
        there = read(path)
        if path == ".github/workflows/check.yml" and (there or called(b"common-check")):  # an older repository names it otherwise
            found += ["to merge: %s does not call the %s check" % ("no workflow" if there is None else path, n)
                      for n in ("common", "version") if (n == "common" or versions) and not called(n.encode() + b"-check")]
        elif there is None:
            found.append("to add: " + path)
        elif path in PROGRAMS and there != data:
            found.append("to merge: %s (not the kit's)" % path)
        elif path in (".gitignore", ".npmrc"):
            rules = {x.strip() for x in there.splitlines()}
            found += ["to merge: %s lacks %s" % (path, x.decode()) for x in data.splitlines()
                      if x.strip() and not x.startswith(b"#") and x.strip() not in rules]
        elif path.endswith(".json") and not holds(settings(there), settings(data)):
            found.append("to merge: %s lacks a setting of the kit" % path)
        elif path == "CLAUDE.md" and not companion and data[data.index(b"<!-- garde -->"):].strip() not in there:
            found.append("to merge: %s lacks the block of the guard, word for word" % path)
    return found


def left(folder):
    """What is still to write: (file, line, mark). Only the files the kit gives are read."""
    found = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "node_modules"))
        for n in sorted(names):
            path = os.path.relpath(os.path.join(base, n), folder)
            if path in PROGRAMS or not (path in ("CLAUDE.md", "AGENTS.md", "README.md", "LICENSE", "passation.conf") or
                                        path.startswith(("dev/CONTEXTE", "dev/AVANCEMENT", ".github/workflows/")) or
                                        "guide" in path.split("/")[:-1] and path.endswith(".md")):
                continue
            if not os.path.isfile(os.path.join(folder, path)):  # a link that leads nowhere
                continue
            with open(os.path.join(folder, path), encoding="utf-8", errors="replace") as f:
                text = f.read().partition("<!-- garde -->")[0]
            for i, line in enumerate(text.splitlines(), 1):
                for m in HOLE.findall(line.replace("<owner>/<repo>", "")):
                    # the AGPL holds a `<year>` of its own, meant for who applies it: only the holder tells the kit's
                    if m in LEFT or m in FILLED and (path != "LICENSE" or m == "<holder>"):
                        found.append((path, i, m))
    return found


def main():
    p = argparse.ArgumentParser(prog="kit/new-repo.py", allow_abbrev=False, usage=__doc__.split("Usage: ")[1].split("The folder is")[0])
    p.add_argument("kind", nargs="?", choices=("private", "public", "companion"))
    p.add_argument("folder", nargs="?")
    p.add_argument("--check", action="store_true")
    p.add_argument("--name")
    p.add_argument("--summary")
    p.add_argument("--image", action="store_true")
    p.add_argument("--guide", action="store_true")
    p.add_argument("--speaks", choices=("english", "french"))
    p.add_argument("--license", choices=("MIT", "none", "other"))
    p.add_argument("--product-version")
    a = p.parse_args()
    if a.check:
        if not a.kind or not a.folder or a.name or a.summary or a.image or a.guide or a.speaks or a.license or a.product_version:
            p.error("--check takes a kind and a folder, nothing else")
        folder = a.folder
        if not os.path.isfile(os.path.join(folder, "CLAUDE.md")):
            die("%s holds no CLAUDE.md: not a repository started from the kit" % folder)
        lines = lacking(a.kind, folder)
    else:
        if not a.kind or not a.folder or not a.name:
            p.error("a kind, a folder and --name are needed")
        folder = a.folder
        if a.summary and (HOLE.search(a.summary) or "\n" in a.summary):
            p.error("--summary is one line, with no <...> in it: the kit marks what is left to write that way")
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", a.name):
            p.error("%s: not a repository name" % a.name)
        if a.kind == "companion":
            if a.name.endswith("-dev"):
                p.error("--name is the product's name: the companion's adds -dev to it")
            if not re.fullmatch(r"v\d+\.\d+\.\d+", a.product_version or ""):
                p.error("--product-version vX.Y.Z is needed: the version the product's CHANGELOG.md opens on")
            if a.image or a.guide or a.speaks or a.license:
                p.error("a companion holds notes only: no --image, --guide, --speaks nor --license")
        elif not (a.summary or "").strip():
            p.error("--summary is needed: one line that says what the repository is and what it delivers")
        elif a.product_version:
            p.error("--product-version is for a companion")
        elif a.kind == "public" and not (a.speaks and a.license):
            p.error("a public repository needs --speaks and --license: both are choices, neither has a default")
        elif a.kind == "private" and (a.speaks or a.license):
            p.error("--speaks and --license are for a public repository")
        if not os.path.isdir(folder):
            die("%s: no such folder" % folder)
        files, tag = assemble(a)
        differ = place(folder, files, a.name + "-dev" if a.kind == "companion" else a.name, a.summary)
        print("%s: %d files of the kit %s" % (folder, len(files) - len(differ), tag))
        if a.license == "other" and not os.path.isfile(os.path.join(folder, "LICENSE")):
            lines = ["to add: LICENSE (the text of the license chosen)"]
        else:
            lines = []
        lines += ["to merge: " + path for path in differ]
    todo = left(folder)
    for line in lines:
        print(line)
    for path, line, mark in todo:
        print("to write: %s:%d %s" % (path, line, mark))
    sys.exit(3 if lines or todo else 0)


if __name__ == "__main__":
    main()
