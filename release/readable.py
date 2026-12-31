#!/usr/bin/env python3
"""Pages written for people stay readable (common-check.yml; GH-183).

Usage: readable.py --target REPO [--base REF] [--head REF] [--summary FILE]

The pages come from the files git holds, never from a list to keep: a new one is followed from its first commit. A block
is dense when a paragraph or a list item goes past PARAGRAPH words, or a table cell past CELL. With --base, exit 1 when
the pages changed since then hold more dense blocks, all together, than before: a new page has to be readable, a page
already dense cannot grow, cutting it always passes, and a change elsewhere is never stopped. Without --base, the same
table and exit 0. The length of a page and the lack of a picture are shown, never refused: they are for the reviewer.
What the check does not read is listed, so that a page left out is seen. Files are read as git blobs, never run.
"""
import argparse
import re
import subprocess
import sys

PARAGRAPH, CELL, PAGE = 80, 40, 800   # words; the organization's own marks, measured on 92 pages on 31 Dec 2026
ALWAYS = re.compile(r"^(guide|docs)/|^README\.mdx?$", re.I)
# What a visitor does not read: agents' instructions, histories, licences, maintainers' notes, tests, models to fill.
LEFT_OUT = re.compile(
    r"(^|/)(CLAUDE(\.local)?|AGENTS|SKILL|CHANGELOG[^/]*|LICEN[CS]ES?[^/]*|NOTICE|CODE_OF_CONDUCT|PULL_REQUEST_TEMPLATE)\.mdx?$"
    r"|(^|/)(\.changes|\.github|\.claude|dev|tests?|node_modules|agents|commands|skills[^/]*)/"
    r"|^kit/(template|french|companion|guide|image|private)/|^(aiguillages|gardes|regles)/|(^|/)claude-block\.md$", re.I)
WORD = re.compile(r"[^\W_]+(?:['’.,/:@-]*[^\W_]+)*")
ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}|~{3,})(.*)")
PICTURE = re.compile(r"!\[[^\]]*\]|<(?:img|picture|video|svg)\b", re.I)
HTML_BLOCK = re.compile(r"</?(?:p|div|table|thead|tbody|tr|t[dh]|[uod]l|li|d[td]|h[1-6]|details|summary|blockquote|br|hr)\b[^>]*>", re.I)


def words(text):
    text = re.sub(r"!?\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", r"\1", text)   # a link counts for its words, not its address
    return len(WORD.findall(re.sub(r"<[^>]+>|https?://\S+", " ", text)))


def blocks(text):
    """The page's blocks, as (line, kind, words), kind being `paragraphe` or `case`; and whether it shows a picture."""
    found, current, start, fence, picture = [], [], 0, None, False

    def close():
        nonlocal current
        if current:
            found.append((start, "paragraphe", words(" ".join(current))))
        current = []

    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group().count("\n"), text.replace("\r\n", "\n"), flags=re.S)
    text = re.sub(r"\A---\n.*?\n---\n", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
    for number, line in enumerate(text.split("\n"), 1):
        line = re.sub(r"^\s*(?:>\s?)+", "", line)
        mark = FENCE.match(line)
        if fence:
            if mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence) and not mark.group(2).strip():
                fence = None
            continue
        if mark and not (mark.group(1)[0] == "`" and "`" in mark.group(2)):
            close()
            fence, picture = mark.group(1), picture or mark.group(2).strip().lower().startswith("mermaid")
            continue
        picture = picture or bool(PICTURE.search(line))
        if line.lstrip().startswith("|"):
            close()
            found += [(number, "case", words(c)) for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            continue
        if not line.strip() or re.match(r"\s{0,3}(#{1,6}\s|\[[^\]]+\]:\s)", line):
            close()
            continue
        for part in enumerate(HTML_BLOCK.split(line)):
            if part[0] or ITEM.match(line):
                close()
            if part[1].strip():
                start = start if current else number
                current.append(part[1])
    close()
    return found, picture


def dense(found):
    return [b for b in found if b[2] > (CELL if b[1] == "case" else PARAGRAPH)]


def is_page(path):
    return bool(re.search(r"\.mdx?$", path, re.I)) and bool(ALWAYS.search(path) or not LEFT_OUT.search(path))


class Repo:
    def __init__(self, target):
        self.target = target

    def git(self, *args):
        return subprocess.run(["git", "-C", self.target, "-c", "core.quotePath=false", *args], check=True,
                              stdout=subprocess.PIPE).stdout

    def files(self, ref):
        """Regular files alone: a link or a submodule is not a page of this repository."""
        rows = self.git("ls-tree", "-r", "-z", ref).decode("utf-8", "surrogateescape").split("\0")
        return [r.split("\t", 1)[1] for r in rows if r.startswith("100")]

    def read(self, ref, path):
        return blocks(self.git("cat-file", "blob", f"{ref}:{path}").decode("utf-8", "replace"))


def plain(text):
    """A file name on one line, that neither the log nor the summary can take for a command or for markup."""
    text = text.encode("utf-8", "replace").decode("utf-8")
    return re.sub(r"[\x00-\x1f\x7f`|<>\[\]]", "?", text).replace("::", "?").replace("##", "?")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True)
    ap.add_argument("--base", default="")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--summary", default="")
    args = ap.parse_args()
    repo = Repo(args.target)
    files = repo.files(args.head)
    pages = {p: repo.read(args.head, p) for p in files if is_page(p)}
    left = [p for p in files if re.search(r"\.(mdx?|html?|rst|adoc)$", p, re.I) and p not in pages]
    say = [f"### Pages lisibles : {len(pages)} pages suivies", ""]
    failed = False
    if args.base:
        fork = repo.git("merge-base", args.base, args.head).decode().strip()
        before = {p: repo.read(fork, p) for p in repo.files(fork) if is_page(p)}
        changed = [p for p in sorted({*before, *pages}) if before.get(p) != pages.get(p)]
        was, now = ({p: dense(side[p][0]) if p in side else [] for p in changed} for side in (before, pages))
        gain = sum(map(len, now.values())) - sum(map(len, was.values()))
        failed = gain > 0
        if failed:
            say += [f"**{gain} bloc(s) trop dense(s) de plus dans les pages modifiées.** À couper en phrases courtes, ou à remplacer "
                    f"par une liste, un tableau ou un schéma. Seuils : {PARAGRAPH} mots par paragraphe ou point de liste, "
                    f"{CELL} par case de tableau.", ""]
            for p in changed:
                old = [b[1:] for b in was[p]]
                for line, kind, count in now[p]:
                    if (kind, count) in old:   # the same block, moved or left alone
                        old.remove((kind, count))
                        continue
                    say.append(f"- {plain(p)}, ligne {line} : {kind} de {count} mots")
                    print(f"::error::Page trop dense : {plain(p)}, ligne {line}, {kind} de {count} mots. "
                          "Couper, ou remplacer par une liste, un tableau ou un schéma.")
            say.append("")
        elif changed:
            say += [f"{len(changed)} page(s) modifiée(s), aucun bloc dense de plus.", ""]
    late = sorted(((p, dense(b), sum(x[2] for x in b), pic) for p, (b, pic) in pages.items()), key=lambda x: -len(x[1]))
    late = [x for x in late if x[1] or (x[2] > PAGE and not x[3])]
    if late:
        say += ["<details><summary>Pages à alléger un jour (rien n'est bloqué)</summary>", "",
                "| Page | Blocs denses | Mots | Visuel |", "|---|---|---|---|"]
        say += [f"| {plain(p)} | {len(d)} | {n} | {'oui' if pic else 'aucun'} |" for p, d, n, pic in late] + ["", "</details>", ""]
    if left:
        folders = {}
        for p in left:
            folders.setdefault(p.rpartition("/")[0] or "racine du dépôt", []).append(p.rpartition("/")[2])
        say += [f"<details><summary>{len(left)} fichiers de texte non suivis</summary>", ""]
        say += [f"- {plain(d)} : {', '.join(map(plain, n[:8]))}{f' et {len(n) - 8} autres' if len(n) > 8 else ''}"
                for d, n in folders.items()] + ["", "</details>", ""]
    print("\n".join(say))
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write("\n".join(say) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
