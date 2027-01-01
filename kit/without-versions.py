#!/usr/bin/env python3
"""Takes the versions out of a repository made from the starter kit, when nothing comes out of it: nobody installs it,
opens it or calls it at a given version (notes, a control, a list). Its pull requests then merge without a number, and it
shows neither a changelog nor releases. Run it once, on the copied files, before the first pull request; run again, it
changes nothing.

Removed: changie's files, CHANGELOG.md and the release workflow. Changed: `check.yml` no longer calls the version check,
`tools/pret.conf` delivers no path, README.md, CLAUDE.md and the backlog's file map no longer speak of versions. Refused, before anything is
written: a repository that already published a version, one that publishes an image, and a file whose text is not the
kit's.

Usage: kit/without-versions.py <repository folder>
Exit codes: 0 done, or already done; 1 refused (nothing written); 2 usage."""
import os
import re
import shutil
import sys

GONE = (".changie.yaml", ".changes", "CHANGELOG.md", "tools/changie.sh", ".github/workflows/release.yml")
CLAUDE = ("- Versions: none. Nothing comes out of this repository, so a pull request carries no changie fragment and "
          "`NOT_DELIVERED` in `tools/pret.conf` matches every path.\n")
# A public repository without versions gets no private companion: its notes would have nowhere to be.
HANDOVER = ("- Handover: this repository has no notes of its own. A pull request carries `Registre: none`; what is left to do goes "
            "to the backlog of the maintainers' control repository.\n")


class Refused(Exception):
    """The repository is not one the kit just made without an image: a person decides."""


def one(pattern, new, text, what, flags=0):
    """`text` with its only match of `pattern` replaced; anything but one match is a file the kit did not write."""
    out, count = re.subn(pattern, lambda m: new, text, flags=flags)
    if count != 1:
        raise Refused("%s: found %d times instead of once" % (what, count))
    return out


def check(text):
    if not re.search(r"(?m)^  version:$", text):
        return text
    if re.search(r"(?m)^  image:$", text):
        raise Refused("check.yml builds an image: a repository that publishes one has versions")
    text = one(r" and\n# `version`, .*?, both called at a pinned\n", " called at a pinned\n", text,
               "check.yml: the sentence on `version`", re.S)
    text = one(r"(?m)^  version:\n(?:    .*\n)+", "", text, "check.yml: the job `version`")
    text = one(r"\bcommon, version, tests\]", "common, tests]", text, "check.yml: the needs of `check`")
    if "needs.version.result" in text:  # the private form names each result
        text = one(r" \$\{\{ needs\.version\.result \}\}", "", text, "check.yml: the result of `version`")
        text = one(r'"success success success"', '"success success"', text, "check.yml: the results expected")
    if "needs.version.result" in text:  # ... and the machine of its final job
        text = one(r"needs\.version\.result != 'success' \|\| ", "", text, "check.yml: the machine of `check`")
    if "version" in re.sub(r"<its version tag>", "", text):
        raise Refused("check.yml still speaks of the version")
    return text


def conf(text):
    text = text.replace("Everything else is\n# delivered: a pull request that changes it needs a changie fragment.",
                        "'.' is\n# every path: nothing comes out of this repository, so nothing takes a version.")
    return one(r"(?m)^NOT_DELIVERED=.*$", "NOT_DELIVERED='.'", text, "tools/pret.conf: NOT_DELIVERED")


def claude(text):
    if "\n" + CLAUDE in text:
        return text
    text = text.replace("(versions, CHANGELOG, repository settings)", "(repository settings)")
    text = text.replace(" The maintainers' notes (context and backlog) are kept outside this repository.", "")
    text = re.sub(r"(?m)^- Handover(?: \(public repository\))?: the maintainers' context and backlog live in .*\n", HANDOVER, text)
    return one(r"(?m)^- Versions: .*\n", CLAUDE, text, "CLAUDE.md: the line `- Versions:`")


def readme(text):
    text = re.sub(r"(?m)^(?:What changed in each version|Ce qui a changé à chaque version ?): .*\n\n?|^\*\*(?:Updates|Mises à jour ?)\*\* ?: <[^>\n]*>\.\n\n?", "", text)
    if "../../releases" in text:
        raise Refused("README.md still leads its readers to the releases: take that sentence out")
    return text


def backlog(text):
    text = re.sub(r"(?m)^\| `CHANGELOG\.md`, `\.changes/`.*\n", "", text)
    text = text.replace("contrôle et publication (appels", "contrôle (appels")
    return text.replace("`tools/pret.conf`, `tools/changie.sh` | source : mise en file, version et fusion", "`tools/pret.conf` | source : mise en file et fusion")


EDITS = ((".github/workflows/check.yml", check), ("tools/pret.conf", conf), ("CLAUDE.md", claude), ("README.md", readme),
         ("dev/AVANCEMENT.md", backlog))


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: %s <repository folder>" % argv[0], file=sys.stderr)
        return 2
    root = argv[1]
    try:
        changes = os.path.join(root, ".changes")
        if os.path.isdir(changes):
            published = sorted(f for f in os.listdir(changes) if re.match(r"v?\d.*\.md$", f))
            if published:
                raise Refused(".changes/%s: this repository already published a version" % published[-1])
        log = os.path.join(root, "CHANGELOG.md")
        if os.path.isfile(log):
            with open(log, encoding="utf-8") as f:
                version = re.search(r"(?m)^#+ \[?v?\d+\.\d.*$", f.read())
            if version:
                raise Refused("CHANGELOG.md, %s: this repository already published a version" % version[0])
        written = []
        for path, edit in EDITS:
            if edit is backlog and not os.path.lexists(os.path.join(root, path)):
                continue  # a public repository has none
            with open(os.path.join(root, path), encoding="utf-8") as f:
                old = f.read()
            new = edit(old)
            if new != old:
                written.append((path, new))
    except (Refused, OSError) as e:
        print("refused, nothing written: %s" % e, file=sys.stderr)
        return 1
    for path, new in written:
        with open(os.path.join(root, path), "w", encoding="utf-8") as f:
            f.write(new)
        print("changed: " + path)
    for path in GONE:
        full = os.path.join(root, path)
        if os.path.lexists(full):
            shutil.rmtree(full) if os.path.isdir(full) and not os.path.islink(full) else os.remove(full)
            print("removed: " + path)
    print("no versions in " + root)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
