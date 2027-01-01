#!/usr/bin/env python3
"""Pages written for people stay readable (common-check.yml; GH-183).

Usage: readable.py --target REPO [--base REF] [--head REF] [--summary FILE]

The pages come from the files git holds, never from a list to keep: a new one is followed from its first commit. A block
is dense when a paragraph or a list item goes past PARAGRAPH words, or a table cell past CELL; its excess is the words
past that limit. With --base, exit 1 when the excess of the pages changed since then grows, taken all together, by more
than MARGIN words, or by more than SMALL with one more dense block; or when that of one page that was there before grows
by more than MARGIN, blocks moved as they were from another page aside, unless a dense page went away and the whole is no
denser. So a page cannot swell, not even while another gets lighter; a correction, a block cut or moved, and a change
elsewhere pass. One thing is let through: a dense page taken away leaves room for another as dense. Without --base, the
same table and exit 0. The length of a page and the lack of a picture are shown, never refused: they are for the reviewer. The text files the check does not read are listed, so that a page left out is seen. Files are read as git
blobs, never run.
"""
import argparse
import re
import subprocess
import sys

PARAGRAPH, CELL, PAGE = 80, 40, 800   # words; the organization's own marks, measured on 92 pages on 31 Dec 2026
MARGIN, SMALL, HUGE = 40, 10, 1_000_000   # words dense pages may gain, words any correction may; bytes past which a file is no page
ALWAYS = re.compile(r"^(guide|docs)/|^README\.(mdx?|markdown)$", re.I)
# What a visitor does not read: agents' instructions, histories, licences, maintainers' notes, tests, models to fill.
LEFT_OUT = re.compile(
    r"(^|/)(CLAUDE(\.local)?|AGENTS|SKILL|CHANGELOG[^/]*|LICEN[CS]ES?[^/]*|NOTICE|CODE_OF_CONDUCT|PULL_REQUEST_TEMPLATE)\.(mdx?|markdown)$"
    r"|(^|/)(\.changes|\.github|\.claude|dev|tests?|node_modules|agents|commands|skills[^/]*)/"
    r"|^kit/(template|french|companion|guide|image|private)/|^(aiguillages|gardes|regles)/|(^|/)claude-block\.md$", re.I)
WORD = re.compile(r"[^\W_]+(?:['’.,/:@-]*[^\W_]+)*")
ITEM = re.compile(r"(\s*)((?:[-*+]|\d+[.)])\s+)")
FENCE = re.compile(r"(?:\s*(?:[-*+]|\d+[.)])\s+)?\s*(`{3,}|~{3,})(.*)")
QUOTE = re.compile(r"\s{0,3}(?:>\s?)+")
RULE = re.compile(r"\s{0,3}([-*_=])(?:\s*\1)*\s*$")
COLUMNS = re.compile(r"\s*\|?(?:\s*:?-+:?\s*\|)+(?:\s*:?-+:?\s*)?$")   # the line under the header of a table
CODE = re.compile(r"(?<!`)(`+)(?!`)(?:(?!\1).)+?\1(?!`)|<!--")
PICTURE = re.compile(r"!\[[^\[\]]*\]|<(?:img|picture|video|svg)\b", re.I)
OPENS = re.compile(r"<(pre|style|script|svg|math)\b|\$\$", re.I)   # code and drawings, not prose
HTML_BLOCK = re.compile(r"<(/?(?:p|div|table|thead|tbody|tr|t[dh]|[uod]l|li|d[td]|h[1-6]|details|summary|blockquote|br|hr))\b[^<>]*>", re.I)


def words(text):
    for _ in range(2):   # a link counts for its words, not its address; twice for a picture inside a link
        text = re.sub(r"!?\[([^\[\]]*)\](?:\([^()]*(?:\([^()]*\)[^()]*)*\)|\[[^\[\]]*\])", r"\1", text)
    return len(WORD.findall(re.sub(r"</?[a-zA-Z!][^<>]*>|https?://\S+", " ", text)))


def without_comments(line, inside):
    """The line without its comments, and whether one stays open; `<!--` in a code span is text."""
    out, at = "", 0
    while True:
        if inside:
            end = line.find("-->", at)
            if end < 0:
                return out, True
            at, inside = end + 3, False
        mark = CODE.search(line, at) if "<!--" in line[at:] else None
        while mark and mark.group() != "<!--":
            mark = CODE.search(line, mark.end())
        if not mark:
            return out + line[at:], False
        out, at, inside = out + line[at:mark.start()], mark.end(), True


def without_drawings(line, last, number):
    """The line without the formulas and drawings it holds whole, and what stays open at its end: a tag or `$$`, only when
    something closes it further on. In a code span, they are text."""
    if "<" not in line and "$$" not in line:
        return line, None
    seen, out, at, never = CODE.sub(lambda m: " " * len(m.group()), line), "", 0, set()
    for m in OPENS.finditer(seen):
        tag = (m.group(1) or "$$").lower()
        if m.start() < at or tag in never:
            continue
        end = re.compile(r"\$\$" if tag == "$$" else f"</{tag}\\s*>", re.I).search(seen, m.end())
        if end:
            out, at = out + line[at:m.start()] + " ", end.end()
        elif last.get(tag, 0) > number and (tag != "$$" or not seen[:m.start()].strip()):
            return out + line[at:m.start()], tag
        else:
            never.add(tag)
    return out + line[at:], None


def cells(line):
    return [words(c) for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def blocks(text):
    """The page's blocks, as (line, kind, words), kind being `paragraph` or `cell`; and whether it shows a picture."""
    found, current, start, kind, picture = [], [], 0, "paragraph", False
    fence = quoted = hidden = None   # what is open: a code block, in a quote or not, a tag whose content is no prose
    comment = table = False
    depth = 0   # where the text of the current list item starts: past four more spaces, it is code

    def close():
        nonlocal current
        if current:
            found.append((start, kind, words(" ".join(current))))
        current = []

    text = text.replace("\r\n", "\n")
    if text.startswith("---\n") and "\n---\n" in text[3:]:
        end = text.index("\n---\n", 3) + 5
        text = "\n" * text.count("\n", 0, end) + text[end:]
    lines = text.split("\n")
    last = {m.lower(): n for n, line in enumerate(lines, 1) if "</" in line or "$$" in line   # where each is closed for the last time
            for m in re.findall(r"</(pre|style|script|svg|math)\s*>", line, re.I) + (["$$"] if "$$" in line else [])}
    for number, line in enumerate(lines, 1):
        quote = QUOTE.match(line) if not (fence and not quoted) else None
        line = line[quote.end():] if quote else line
        if fence and quoted and not quote:   # the code block ends with the quote that holds it
            fence = None
        mark = FENCE.match(line)
        if fence:
            if mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence) and not mark.group(2).strip():
                fence = None
            continue
        line, comment = without_comments(line, comment)
        if hidden:
            end = re.search(r"\$\$" if hidden == "$$" else f"</{hidden}\\s*>", line, re.I)
            if not end:
                continue
            line, hidden = line[end.end():], None
        indent = len(line) - len(line.lstrip())
        item = ITEM.match(line)
        if line.strip() and not item and indent < min(depth, 2) and not current:
            depth = 0   # out of the list
        if indent >= depth + 4 and not current and not (item and depth):
            continue   # code, by its indentation
        mark = FENCE.match(line)
        if mark and not (mark.group(1)[0] == "`" and "`" in mark.group(2)):
            close()
            fence, quoted, picture = mark.group(1), bool(quote), picture or mark.group(2).strip().lower().startswith("mermaid")
            continue
        picture = picture or bool(PICTURE.search(line))
        line, hidden = without_drawings(line, last, number)
        table = table and bool(line.strip())
        if COLUMNS.match(line) and "|" in line and current:   # a table without bars at its edges
            found += [(number - 1, "cell", n) for n in cells(current.pop())]
            table = True
            close()
            continue
        if table or line.lstrip().startswith("|"):
            close()
            found += [(number, "cell", n) for n in cells(line)]
            continue
        heading = re.match(r"\s{0,3}#{1,6}\s+(.*)", line)
        if heading:
            close()
            start, kind, current = number, "paragraph", [heading.group(1)]
            close()
            continue
        if not line.strip() or RULE.match(line) or re.match(r"\s{0,3}\[[^\]^][^\]]*\]:\s", line):
            close()
            kind = "paragraph" if kind != "cell" or not line.strip() else kind
            continue
        if item:
            close()
            depth, kind = len(item.group()), "paragraph"
        for i, part in enumerate(HTML_BLOCK.split(line)):
            if i % 2:
                close()
                if part.lower() != "br":
                    kind = "cell" if part.lower() in ("td", "th") else "paragraph"
            elif part.strip():
                start = start if current else number
                current.append(part)
    close()
    return found, picture


def dense(found):
    return [b for b in found if b[2] > (CELL if b[1] == "cell" else PARAGRAPH)]


def excess(blocks):
    return sum(b[2] - (CELL if b[1] == "cell" else PARAGRAPH) for b in blocks)


def is_page(path):
    return bool(re.search(r"\.(mdx?|markdown)$", path, re.I)) and bool(ALWAYS.search(path) or not LEFT_OUT.search(path))


class Repo:
    def __init__(self, target):
        self.target = target

    def git(self, *args):
        return subprocess.run(["git", "-C", self.target, "-c", "core.quotePath=false", *args], check=True,
                              stdout=subprocess.PIPE).stdout

    def files(self, ref):
        """The regular files alone, path -> blob: a link or a submodule is not a page of this repository."""
        rows = self.git("ls-tree", "-r", "-z", ref).decode("utf-8", "surrogateescape").split("\0")
        return {r.split("\t", 1)[1]: r.split("\t", 1)[0].split()[2] for r in rows if r.startswith("100")}

    def read(self, blobs):
        """blob -> its blocks, in one call of git; a file too big to be a page is not read."""
        ids = sorted(set(blobs))
        data = subprocess.run(["git", "-C", self.target, "cat-file", "--batch"], input="".join(i + "\n" for i in ids).encode(),
                              check=True, stdout=subprocess.PIPE).stdout
        out, at = {}, 0
        for i in ids:
            head = data.index(b"\n", at)
            size = int(data[at:head].split()[2])
            if size <= HUGE:
                out[i] = blocks(data[head + 1:head + 1 + size].decode("utf-8", "replace"))
            at = head + size + 2
        return out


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
    fork = repo.git("merge-base", args.base, args.head).decode().strip() if args.base else ""
    old_files = repo.files(fork) if fork else {}
    read = repo.read([i for side in (files, old_files) for p, i in side.items() if is_page(p)])
    pages, before = ({p: read[i] for p, i in side.items() if is_page(p) and i in read} for side in (files, old_files))
    left = [p for p in files if re.search(r"\.(mdx?|markdown|html?|rst|adoc|txt)$|(^|/)README$", p, re.I) and p not in pages]
    say = [f"### Readable pages: {len(pages)} followed", ""]
    failed = False
    if fork:
        changed = [p for p in sorted({*before, *pages}) if before.get(p) != pages.get(p)]
        was, now = ({p: dense(side[p][0]) if p in side else [] for p in changed} for side in (before, pages))
        for p in changed:   # a block that is on both sides says nothing: left alone, or moved, first in its page then elsewhere
            for q in [p, *changed]:
                for b in list(now[p]):
                    same = next((o for o in was[q] if o[1:] == b[1:]), None)
                    if same:
                        was[q].remove(same)
                        now[p].remove(b)
        all_was, all_now = ([b for p in changed for b in side[p]] for side in (was, now))
        gain, more = excess(all_now) - excess(all_was), len(all_now) - len(all_was)
        whole = gain > MARGIN or (gain > SMALL and more > 0)
        merged = gain <= 0 and any(was[p] for p in changed if p not in pages)   # a page gone, its text in another, less dense in all
        swollen = [] if merged else [p for p in changed if p in before and p in pages and excess(now[p]) - excess(was[p]) > MARGIN]
        failed = bool(whole or swollen)
        if failed:
            limits = f"{PARAGRAPH} words in a paragraph or a list item, {CELL} in a table cell"
            grown = f"The pages changed hold {gain} more words" if whole else "A page holds more words"
            say += [f"**{grown} in blocks too dense to read.** Cut them into short sentences, or turn "
                    f"them into a list, a table or a drawing. A block is dense past {limits}.", ""]
            for p in changed if whole else swollen:
                for line, kind, count in now[p]:
                    say.append(f"- {plain(p)}, line {line}: {kind} of {count} words")
                    print(f"::error::Page too dense: {plain(p)}, line {line}, {kind} of {count} words "
                          f"({CELL if kind == 'cell' else PARAGRAPH} at most). Cut it, or turn it into a list, a table or a drawing.")
            say.append("")
        elif changed:
            say += [f"{len(changed)} page(s) changed, none denser.", ""]
    late = sorted(((p, dense(b), sum(x[2] for x in b), pic) for p, (b, pic) in pages.items()), key=lambda x: -len(x[1]))
    late = [x for x in late if x[1] or (x[2] > PAGE and not x[3])]
    if late:
        say += ["<details><summary>Pages to lighten one day (nothing is refused)</summary>", "",
                "| Page | Dense blocks | Words | Picture |", "|---|---|---|---|"]
        say += [f"| {plain(p)} | {len(d)} | {n} | {'yes' if pic else 'none'} |" for p, d, n, pic in late] + ["", "</details>", ""]
    if left:
        folders = {}
        for p in left:
            folders.setdefault(p.rpartition("/")[0] or "root", []).append(p.rpartition("/")[2])
        say += [f"<details><summary>{len(left)} text files not followed</summary>", ""]
        say += [f"- {plain(d)}: {', '.join(map(plain, n[:8]))}{f' and {len(n) - 8} more' if len(n) > 8 else ''}"
                for d, n in folders.items()] + ["", "</details>", ""]
    print("\n".join(say))
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write("\n".join(say) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
