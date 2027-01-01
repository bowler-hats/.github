#!/usr/bin/env python3
"""The site of a repository's guide: the same pages as its guide/ folder, laid out to be read, with a menu and a search.

Usage: site/build.py --check --target <repository>
       site/build.py --target <repository> --repo <owner>/<name> --out <folder> --zensical <program> [--branch main]
--check reads the guide only (standard library, nothing installed): every link and picture leads to a file or a heading
that exists, and a page writes no HTML but the few tags of WRITTEN. A repository without a guide passes.
Without it, builds the site in <folder>, which must not exist: the pages of the guide, its pictures, the font and the
diagram library that `npm ci` puts beside this file. A page asks nothing of another site.

The repository is data. A symbolic link in the guide is refused (it would publish a file from elsewhere). Nothing in a
page can act or call another site: its source is held to WRITTEN, then what comes out of it is read again (Built). Only
pages and pictures are published. The site is configured here and nowhere else: a repository sets nothing.
Exit codes: 0 done; 1 something to fix in the guide, named; 2 usage.
"""

import argparse
import base64
import hashlib
import html
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote, urljoin

HERE = Path(__file__).resolve().parent
SKIPPED = {".git", "node_modules", "test", "tests"}
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg"}
# The address in `[text](address "title")`, `[name]: address`, and in the href or src of an HTML tag.
LINK = re.compile(r"""(?P<before>\]\(\s*<?|^ {0,3}\[[^\]^]+\]:\s+<?|<[a-zA-Z][^<>]*\s(?:href|src|srcset)=["'])(?P<to>(?<=\]\(<)[^<>\n]+(?=>)|[^\s"'<>()]+(?:\([^\s()]*\)[^\s"'<>()]*)*)""", re.M)
ITEM = re.compile(r"^( *)([-*+]|\d+[.)])( +)")
FENCE = re.compile(r"^[ >]*(```+|~~~+)")
CODE = re.compile(r"(?<![\\`])(`+)(?!`).*?(?<!`)\1(?!`)|<!--.*?(?:-->|\Z)", re.S)
ELSEWHERE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*:|//)")
# The HTML a page may write, a whole tag on a line; `<https://example.com>` is a link of Markdown.
WRITTEN = re.compile(r"""</?(?P<tag>a|abbr|b|blockquote|br|code|d[dlt]|del|details|div|em|figcaption|figure|h[1-6]|hr|i|img|ins|kbd|li|ol|p|picture"""
                     r"""|pre|s|small|source|span|strong|sub|summary|sup|table|tbody|t[dhr]|thead|ul|var)(?P<set>(?:\s+(?:align|alt|class|colspan|"""
                     r"""height|href|id|media|name|open|rowspan|src|srcset|start|title|type|valign|width)(?:="[^"<>]*"|='[^'<>]*'|=[\w.%-]+)?)*)\s*/?>""")
FRENCH = re.compile(r"\b(?:le|la|les|des|une|est|dans|pour|avec|qui|sur)\b", re.I)
ENGLISH = re.compile(r"\b(?:the|and|of|to|is|in|for|with|that|on|it)\b", re.I)
WORDS = {
    "fr": {"home": "Accueil", "light": "Passer en clair", "dark": "Passer en sombre", "code": "Le projet sur GitHub"},
    "en": {"home": "Home", "light": "Light colours", "dark": "Dark colours", "code": "This project on GitHub"},
}


class Refused(Exception):
    """What someone has to fix in the guide, one line each."""


def find_guide(target):
    """The one folder guide/ that opens on a README.md, wherever the repository keeps it; None without one."""
    found = []
    for base, dirs, names in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED)
        if os.path.basename(base) == "guide" and base != str(target) and "README.md" in names:
            found.append(Path(base))
            dirs[:] = []
    if len(found) > 1:
        raise Refused(["several guides, one expected: " + ", ".join(str(g.relative_to(target)) for g in found)])
    return found[0] if found else None


def text_of(page, target):
    try:
        return page.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise Refused(["%s: not a text in UTF-8" % page.relative_to(target)]) from None


def pages(guide):
    """The guide's pages. A link in the folder, even to a file of the repository, is refused."""
    links = [p for p in sorted(guide.rglob("*")) if p.is_symlink()] + ([guide] if guide.is_symlink() else [])
    if links:
        raise Refused(["%s: a symbolic link, put the file itself" % p.relative_to(guide.parent) for p in links])
    odd = [p for p in sorted(guide.rglob("*")) if re.search(r"[\x00-\x1f\x7f<>\"&\\]", p.name)]
    if odd:
        raise Refused(["%s: a name of file with a mark that an address does not take" % p.relative_to(guide.parent) for p in odd])
    return sorted(p for p in guide.rglob("*.md") if p.is_file())


def parts(text):
    """The text cut in (is it prose, piece): the code and the comments, in a block or in a line, are never touched."""
    out, fence, listed, before, chunk = [], None, False, "", ""

    def cut():  # a paragraph, a list item, a row: code goes from a line of it to the next, a comment to its end
        nonlocal chunk
        at = 0
        for code in CODE.finditer(chunk):
            if code.start() >= at:
                out.extend([(True, chunk[at:code.start()]), (None if code[0].startswith("<!--") else False, code[0])])
                at = code.end()
        out.append((True, chunk[at:]))
        chunk = ""

    for line in text.splitlines(keepends=True):
        if fence:
            mark = FENCE.match(line)
            out.append((False, line))
            if mark and mark[1].startswith(fence) and line.strip(" >\r\n") == mark[1]:
                fence = None
            before = line
            continue
        if "<!--" in chunk:
            last = [c[0] for c in CODE.finditer(chunk)][-1:]
            if last and last[0].startswith("<!--") and not last[0].endswith("-->"):  # still open: it takes blank lines too
                chunk += line
                continue
        item, before, empty = ITEM.match(line), line, not before.strip()
        if line.strip():
            listed = bool(item) or listed and (line.startswith(" ") or not empty)
        deep = line.startswith("    ") and not listed
        mark = None if deep else FENCE.match(line)
        if mark and not (mark[1][0] == "`" and "`" in line[mark.end():]):
            cut()
            fence = mark[1]
            out.append((False, line))
        elif deep and empty and line.strip():  # code, by its indentation
            cut()
            before = ""
            out.append((False, line))
        else:
            if item or not line.strip() or re.match(r" {0,3}(#{1,6} |[|>])", line):
                cut()
            chunk += line
    cut()
    # `[text with `code`](address)` is cut in the middle, but `](address)` stays whole
    return out


def prose(text, change):
    return "".join(change(piece) if words else piece for words, piece in parts(text) if words is not None)


def lines_of(text):
    """The lines of the page with the code they quote, the blocks of code and the comments left empty."""
    return "".join(piece if words or piece.startswith("`") and not piece.endswith("\n") else re.sub(r"[^\n]", "", piece)
                   for words, piece in parts(text)).splitlines()


def title(text, otherwise):
    """The first heading, as a name: without its marks, nor any that could open a tag where the theme writes it."""
    found = re.search(r"^# +(.+?)\s*#*$", "\n".join(lines_of(text)), re.M)
    return name(found[1]) if found else otherwise


def name(heading):
    bare = html.unescape(re.sub(r"[`*]|\[([^\]]*)\]\([^)]*\)", lambda m: m[1] or "", WRITTEN.sub("", heading)))
    return re.sub(r"[\x00-\x1f\x7f]", "", bare).replace("<", "‹").replace(">", "›").strip()


def slug(text, separator="-"):
    """The name GitHub gives to a heading. The site asks for it too (`toc` in configuration()): a link works on both."""
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", separator)


def slugify():
    return slug


def anchors(text):
    """The names GitHub gives to the headings, plus those the page writes itself, each with its name on the site: the
    same, but for the second heading of a name, `a-1` on GitHub and `a_1` here."""
    seen, names = {}, {}
    lines = lines_of(text)
    for line, under in zip(lines, lines[1:] + [""]):
        found = re.match(r" {0,3}#{1,6} +(.+?)\s*#*$", line) or \
            re.match(r" {0,3}(?:=+|-+)\s*$", under) and re.match(r" {0,3}([^\s>|#].*?)\s*$", line)
        if found:
            heading = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", found[1])
            heading = html.unescape(re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", heading))
            name = slug(re.sub(r"<[^>]*>", "", heading))
            names[name if name not in seen else "%s-%d" % (name, seen[name])] = "%s_%d" % (name, seen[name]) if name in seen else name
            seen[name] = seen.get(name, 0) + 1
        names.update((n, n) for n in re.findall(r"""<[a-zA-Z][^<>]*\s(?:id|name)=["']([^"']+)["']""", line))
    return names


def leads(target, page, to):
    """Where a link of a page goes: (path, anchor), the path None for an address outside the repository's files."""
    path, _, anchor = to.partition("#")
    if ELSEWHERE.match(to) or to.startswith("/"):
        return None, anchor
    real = Path(os.path.normpath(page.parent / unquote(path.partition("?")[0]))) if path else page
    return (real if real == target or target in real.parents else None), anchor


def exact(target, path):
    """Whether the path exists with these very letters: GitHub tells `Page.md` from `page.md`, some disks do not."""
    here = target
    for part in path.relative_to(target).parts:
        if not here.is_dir() or part not in os.listdir(here):
            return False
        here = here / part
    return True


def picture(m, text):
    """Whether the address found by LINK is the one of a picture; `text` is the page, where a named address is used."""
    if m["before"].startswith("<"):
        return bool(re.search(r"\ssrc(set)?=.$", m["before"]))
    if m["before"].lstrip().startswith("["):
        used = re.escape(m["before"].strip()[1:].partition("]")[0])
        return bool(re.search(r"!\[[^\]]*\]\[%s\]|!\[%s\](?![(\[])|!\[%s\]\[\]" % (used, used, used), text, re.I))
    return bool(re.search(r"!\[[^\]]*$", m.string[:m.start()]))


def unwritten(piece):
    """What a piece of prose holds of HTML that is not in WRITTEN: to refuse, or a word in < > that a browser swallows."""
    for m in re.finditer(r"(?<!\]\()<(?=[a-zA-Z/!?])[^>\n]*>?", piece):
        if not WRITTEN.fullmatch(m[0]) and not re.fullmatch(r"<((https?://|mailto:)[^\s<>\"]+|[\w.+-]+@[\w.-]+)>", m[0]):
            yield "`%s` is not for a guide: a word in < > goes between backquotes, a tag GitHub shows stands on one line" % m[0].strip()


def check(target, guide):
    """The links that lead nowhere, one line each."""
    wrong = []
    for page in pages(guide):
        text, where = text_of(page, target), page.relative_to(target)
        if text.startswith("---"):
            wrong.append("%s: starts with `---`, a header GitHub shows as a table: start with the title" % where)
        for words, piece in parts(text):
            if words:
                wrong += ["%s: %s" % (where, why) for why in unwritten(piece)]
            for m in LINK.finditer(piece) if words else ():
                real, anchor = leads(target, page, m["to"])
                why = None
                if picture(m, text) and ELSEWHERE.match(m["to"]):
                    why = "a picture from another site: put it in the repository"
                elif m["to"].startswith("/"):
                    why = "start it from the page, not from the root"
                elif real is None:
                    continue
                elif not exact(target, real):
                    why = "no such file"
                elif picture(m, text) and not (real.is_file() and real.suffix.lower() in PICTURES):
                    why = "not a picture"
                elif anchor and "?" not in m["to"] and real.suffix == ".md" and unquote(anchor) not in anchors(text_of(real, target)):
                    why = "no such heading"
                if why:
                    wrong.append("%s: the link `%s` leads nowhere (%s)" % (where, m["to"], why))
    return wrong


def layout(text):
    """GitHub nests a list under its text, Zensical wants four spaces a level. French quotes keep their space unbroken."""
    out, stack, fence = [], [], None
    for line in text.split("\n"):
        indent = len(line) - len(line.lstrip(" "))
        if line.strip() and not (fence and indent < fence[0]):
            while stack and indent < stack[-1]:
                stack.pop()
            new = " " * 4 * len(stack) + line[stack[-1] if stack else 0:]
        else:
            new = line
        mark = re.match(r" *(```+|~~~+)", line)
        if mark:
            fence = None if fence and line.strip() == fence[1] else fence or (indent, mark[1])
        elif not fence:
            item = ITEM.match(line)
            if item:
                if not stack and out and out[-1].strip() and not ITEM.match(out[-1]) and not out[-1].startswith((" ", "|")):
                    out.append("")  # GitHub opens a list right under a paragraph
                stack.append(len(item[0]))
        out.append(new)
    return prose("\n".join(out), lambda s: s.replace("« ", "«\u00a0").replace(" »", "\u00a0»"))


def way_back(text, page, home):
    """Takes out the line of links to the guide's home that each page carries for GitHub: the site has its menu."""
    line = re.compile(r"^\[[^\]\n]+\]\([^)\n]+\)(?: *[·|] *\[[^\]\n]+\]\([^)\n]+\))*[ ]*\n+", re.M)

    def one(m):
        first = LINK.search(m[0])["to"]
        return "" if Path(os.path.normpath(page.parent / first.partition("#")[0])) == home else m[0]
    return text if page == home else line.sub(one, text, count=1)


def menu(guide, folder, entry):
    """The menu follows the links of the folder's README.md, in its order and under its headings."""
    seen, groups = set(), [[None, []]]
    for line in lines_of((folder / "README.md").read_text(encoding="utf-8-sig")):
        heading = re.match(r"## +(.+?)\s*#*$", line)
        if heading:
            groups.append([name(heading[1]), []])
        for m in LINK.finditer(CODE.sub("", line)):
            page, _ = leads(guide, folder / "README.md", m["to"])
            if page and page.is_dir():
                page = page / "README.md"
            if not page or page in seen or page.suffix != ".md" or not page.is_file() or page == folder / "README.md" or folder not in page.parents:
                continue
            seen.add(page)
            deeper = page.name == "README.md"
            groups[-1][1].append({list(entry(page))[0]: [list(entry(page).values())[0]] + menu(guide, page.parent, entry)}
                                 if deeper else entry(page))
    rest = [entry(p) for p in sorted(folder.glob("*.md")) if p not in seen and p.name != "README.md"]
    groups = [g for g in groups if g[1]]
    if len(groups) < 2:
        return [i for g in groups for i in g[1]] + rest
    return [x for name, items in groups for x in ([{name: items}] if name and len(items) > 1 else items)] + rest


def toml(value):
    if isinstance(value, dict):
        return "{" + ", ".join("%s = %s" % (json.dumps(k, ensure_ascii=False), toml(v)) for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml, value)) + "]"
    return json.dumps(value, ensure_ascii=False)


def configuration(name, language, address, nav, foot):
    words = WORDS[language]
    return """[project]
site_name = %s
site_url = %s
use_directory_urls = false
nav = %s
extra_css = ["site/fonts.css", "site/site.css"]
copyright = %s

[project.theme]
language = "%s"
font = false
features = ["navigation.sections", "navigation.indexes", "navigation.top", "navigation.footer", "search.highlight", "content.code.copy", "toc.follow"]

[[project.theme.palette]]
media = "(prefers-color-scheme: light)"
scheme = "default"
toggle = {icon = "lucide/sun", name = %s}

[[project.theme.palette]]
media = "(prefers-color-scheme: dark)"
scheme = "slate"
toggle = {icon = "lucide/moon", name = %s}

[project.markdown_extensions.tables]
[project.markdown_extensions.md_in_html]
[project.markdown_extensions.footnotes]
[project.markdown_extensions.toc]
permalink = true
slugify = {object = "build.slugify"}
[project.markdown_extensions.pymdownx.superfences]
custom_fences = [{name = "mermaid", class = "mermaid", format = "pymdownx.superfences.fence_code_format"}]
[project.markdown_extensions.pymdownx.highlight]
[project.markdown_extensions.pymdownx.tasklist]
[project.markdown_extensions.pymdownx.tilde]
subscript = false
""" % (toml(name), toml(address), toml(nav), toml(foot), language, toml(words["dark"]), toml(words["light"]))


class Built(html.parser.HTMLParser):
    """What a built page holds that can act or call another site. The page 404.html tells what comes from the theme: the
    names it shows went through name(), and nothing else of the guide is in it. Outside of it, only what HARMLESS names
    is accepted, so that a tag nobody thought of is refused."""
    HARMLESS = set("""a abbr article aside b blockquote body br button caption circle code col colgroup dd del details div dl dt ellipse em
        figcaption figure footer g h1 h2 h3 h4 h5 h6 head header hr html i img input ins kbd label li line main mark nav ol p path picture
        polygon polyline pre rect s section small source span strong sub summary sup svg table tbody td tfoot th thead title tr ul var""".split())
    FETCHED = {"src", "srcset", "poster", "data", "background", "xlink:href"}

    def __init__(self, page, root):
        super().__init__()
        self.root = re.compile(r"^((\.\./)+|\./|%s)" % re.escape(root))  # 404.html is read from any depth: it says /name/
        self.open, self.found, self.leads, self.ids, self.inline = None, {}, set(), set(), []
        self.feed(page.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        for n, value in attrs:
            if n in ("href", "src") and tag != "link" and value:
                self.leads.add(value)
            if n == "id" or n == "name" and tag == "a":
                self.ids.add(value)
        # the way to the site's root changes with the depth of the page, and so does the data the theme reads there
        attrs = tuple((n, self.root.sub("", v or "")) for n, v in attrs)
        first = dict(reversed(attrs))  # a browser keeps the first of two attributes of a name
        data = tag == "script" and first.get("type") == "application/json"
        way = tag == "link" and first.get("rel") in ("canonical", "prev", "next")
        if tag not in self.HARMLESS and not data and not way:
            self.found[(tag, attrs)] = "<%s>" % tag
        self.open = (tag, attrs) if tag in ("script", "style") and not data else None
        if tag == "script" and not data:
            self.inline.append("")
        for n, value in attrs:
            bare = re.sub(r"[\x00-\x20]", "", value).lower()
            if n.startswith("on") or n in ("srcdoc", "formaction", "ping") or n == "href" and re.match(r"(javascript|vbscript|data):", bare) \
                    or n == "style" and "(" in value or n in self.FETCHED and re.search(r"(^|,)([a-z][a-z0-9+.-]*:|[/\\]{2})", bare):
                self.found[(tag, n, value)] = "<%s %s=...>" % (tag, n)

    def handle_data(self, data):
        if self.open and self.open[0] == "script":
            self.inline[-1] += data
        if self.open and data.strip():
            self.found[(*self.open, re.sub(r'new URL\("[^"]*",location\)', "", data))] = "<%s>" % self.open[0]

    def handle_endtag(self, tag):
        self.open = None

    def odd(self, data):  # a comment or a declaration: a browser may end it earlier than this parser
        if data.lower() != "doctype html":
            self.found[("!", data)] = "<!%s" % data[:20]

    handle_comment = handle_decl = handle_pi = unknown_decl = odd


def lost(site, built, page):
    """The links of a built page that lead nowhere in the site: this program and Zensical did not read the page alike."""
    for to in sorted(built[page].leads):
        path, _, anchor = to.partition("#")
        if ELSEWHERE.match(to):
            continue
        real = Path(os.path.normpath(page.parent / unquote(path.partition("?")[0]))) if path else page
        real = real / "index.html" if real.is_dir() else real
        if not real.is_file() or anchor and real in built and unquote(anchor) not in built[real].ids:
            yield "the link `%s` leads nowhere once laid out: is it inside code, or next to a lone backquote?" % to


def policy(page):
    """What a browser may run and fetch for this page: the site's own files and the theme's own scripts, nothing else.
    It holds for what this program cannot read, such as the labels of a diagram."""
    scripts = " ".join("'sha256-%s'" % base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode() for s in page.inline if s)
    return '<meta http-equiv="Content-Security-Policy" content="%s">' % (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; object-src 'none'; "
        "base-uri 'none'; form-action 'none'; script-src 'self' " + scripts)


def drawing(path, shown):
    """An SVG holds a drawing and nothing that acts, for who opens it alone."""
    try:
        text = path.read_text(encoding="utf-8-sig")
        if re.search(r"<!(?!--)|<\?(?!xml )", re.sub(r"<!DOCTYPE svg( PUBLIC \"[^\"<>]*\" \"[^\"<>]*\")?>", "", text)):
            raise ValueError
        for node in ET.fromstring(text).iter():
            tag = node.tag.rpartition("}")[2].lower() if isinstance(node.tag, str) else ""
            if "xhtml" in str(node.tag) or tag in ("script", "foreignobject", "iframe", "handler", "animate", "set", "embed", "object"):
                raise ValueError
            values = {n.rpartition("}")[2].lower(): v for n, v in node.attrib.items()}
            if tag == "style":
                values["style"] = "".join(node.itertext())
            for n, value in values.items():
                if n in ("href", "src") and re.match(r"#|data:image/(png|jpeg|gif|webp);", value):
                    continue
                if n.startswith("on") or n in ("href", "src") or not n.startswith(("aria-", "data-")) and \
                        re.search(r"@import|url\(\s*[\"']?\s*[^#\s\"']|image-set|https?:|//|\\", value, re.I):
                    raise ValueError
    except (UnicodeDecodeError, ET.ParseError, ValueError):
        raise Refused(["%s: a drawing alone, please: no script, no animation, no address, nothing from another file" % shown]) from None


def fetched(folder):
    """The font and the diagram library, from the packages `npm ci` put beside this file."""
    inter = HERE / "node_modules/@fontsource/inter"
    folder.mkdir()
    css = ""
    for name in ("%s-%d" % (s, w) for w in (400, 500, 600) for s in ("latin-ext", "latin")):
        shutil.copy(inter / "files" / ("inter-%s-normal.woff2" % name), folder)
        css += (inter / (name + ".css")).read_text(encoding="utf-8").replace("./files/", "") + "\n"
    (folder / "fonts.css").write_text(css, encoding="utf-8")
    shutil.copy(inter / "LICENSE", folder / "inter-LICENSE.txt")
    shutil.copy(HERE / "theme/site.css", folder)
    mermaid = HERE / "node_modules/@mermaid-js/tiny"
    shutil.copy(mermaid / "dist/mermaid.tiny.js", folder / "mermaid.js")
    shutil.copy(mermaid / "LICENSE", folder / "mermaid-LICENSE.txt")


def build(target, guide, repo, branch, out, zensical):
    found = pages(guide)
    text = {p: text_of(p, target) for p in found}
    home = guide / "README.md"
    whole = "\n".join(text.values())
    language = "fr" if len(FRENCH.findall(whole)) > len(ENGLISH.findall(whole)) else "en"
    owner, _, address = repo.partition("/")
    front = target / "README.md"
    shown = title(text_of(front, target), address) if front.is_file() else address
    log = target / "CHANGELOG.md"
    version = re.search(r"^## (v\d+\.\d+\.\d+) ", text_of(log, target), re.M) if log.is_file() else None
    github = "https://github.com/" + repo
    foot = '<a href="%s">%s</a>' % (github, WORDS[language]["code"])
    if version:
        foot += ' · <a href="%s/releases">%s</a>' % (github, version[1])
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        docs = work / "docs"
        for file in sorted(guide.rglob("*")):  # what is neither a page nor a picture stays on GitHub, links to it too
            if file.is_file() and file.suffix.lower() in PICTURES:
                if file.suffix.lower() == ".svg":
                    drawing(file, file.relative_to(target))
                (docs / file.relative_to(guide)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(file, docs / file.relative_to(guide))
        docs.mkdir(exist_ok=True)
        if (docs / "site").exists() or (docs / "elsewhere").exists():
            raise Refused(["guide/site and guide/elsewhere: names this site keeps for itself"])
        fetched(docs / "site")

        def link(page):
            def change(m):
                real, anchor = leads(target, page, m["to"])
                if ELSEWHERE.match(m["to"]):
                    return m[0]
                if real and (real == guide or guide in real.parents) and "?" not in m["to"]:
                    if real.is_dir() and (real / "README.md").is_file():  # GitHub shows the README of a folder
                        real = real / "README.md"
                    if real in text:
                        heading = anchors(text[real]).get(unquote(anchor), anchor)
                        return m["before"] + ("" if real == page and anchor else quote(os.path.relpath(real, page.parent))) + ("#" + heading if anchor else "")
                    if real.suffix.lower() in PICTURES:
                        return m["before"] + quote(os.path.relpath(real, page.parent))
                if real and picture(m, text[page]):  # a picture kept elsewhere in the repository comes along
                    if any(p.is_symlink() for p in [real, *real.parents] if target in p.parents):
                        raise Refused(["%s: the picture %s is a symbolic link" % (page.relative_to(target), m["to"])])
                    if real.suffix.lower() == ".svg":
                        drawing(real, real.relative_to(target))
                    copy = docs / "elsewhere" / real.relative_to(target)
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(real, copy)
                    return m["before"] + quote(os.path.relpath(copy, (docs / page.relative_to(guide)).parent))
                # as GitHub reads it from the page's own address
                return m["before"] + urljoin("%s/blob/%s/%s" % (github, branch, page.relative_to(target).as_posix()), m["to"])
            return change

        for page in found:
            body = way_back(text[page], page, home)
            (docs / page.relative_to(guide)).parent.mkdir(parents=True, exist_ok=True)
            (docs / page.relative_to(guide)).write_text(layout(prose(body, lambda s, p=page: LINK.sub(link(p), s))), encoding="utf-8")
        nav = [{WORDS[language]["home"]: "README.md"}] + menu(guide, guide, lambda p: {
            title(text[p], p.parent.name if p.name == "README.md" else p.stem): p.relative_to(guide).as_posix()})
        (work / "zensical.toml").write_text(configuration(shown, language, "https://%s.github.io/%s/" % (owner.lower(), address), nav, foot), encoding="utf-8")
        run = subprocess.run([str(zensical), "build", "--clean"], cwd=work, capture_output=True, text=True,
                             env={**os.environ, "PYTHONPATH": str(HERE), "PYTHONDONTWRITEBYTECODE": "1", "NO_COLOR": "1"})
        if run.returncode:
            raise Refused(["the site is not built:"] + (run.stdout + run.stderr).strip().splitlines()[-30:])
        site = work / "site"
        theme, wrong = Built(site / "404.html", "/%s/" % address).found, []
        built = {page: Built(page, "/%s/" % address) for page in sorted(site.rglob("*.html"))}
        for page, seen in built.items():
            what = ["%s is not for a guide" % seen.found[k] for k in seen.found if k not in theme]
            wrong += ["%s: %s" % (page.relative_to(site).with_suffix(".md"), w) for w in what or (lost(site, built, page) if page.name != "404.html" else ())]
            written = page.read_text(encoding="utf-8")
            head, mark, tail = written.partition('<meta charset="utf-8">')
            if not mark:
                raise Refused(["%s: no place for the page's policy: did the theme change?" % page.name])
            if 'class="mermaid"' in written:  # the library, only where there is a diagram
                script = '<script src="%s"></script>' % os.path.relpath(site / "site/mermaid.js", page.parent)
                tail = tail.replace("</head>", script + "</head>", 1)
            page.write_text(head + mark + policy(seen) + tail, encoding="utf-8")
        if wrong:
            raise Refused(wrong)
        shutil.copytree(site, out)
    return len(found), language, shown


def main():
    p = argparse.ArgumentParser(prog="site/build.py", allow_abbrev=False, usage=__doc__.split("Usage: ")[1].split("--check reads")[0])
    p.add_argument("--check", action="store_true")
    p.add_argument("--target", required=True)
    p.add_argument("--repo")
    p.add_argument("--branch", default="main")
    p.add_argument("--out")
    p.add_argument("--zensical")
    a = p.parse_args()
    target = Path(a.target).resolve()
    if not target.is_dir():
        p.error("%s: no such folder" % a.target)
    if not a.check and not (re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", a.repo or "") and a.out and a.zensical and not os.path.lexists(a.out)):
        p.error("--repo <owner>/<name>, --out (a folder that does not exist yet) and --zensical are needed")
    try:
        if not a.check:
            other = [f.name for f in sorted((target / ".github/workflows").glob("*.y*ml")) if "/deploy-pages@" in f.read_text(encoding="utf-8")]
            if other:
                raise Refused(["%s already publishes the site of this repository: each would erase the other" % other[0]])
        guide = find_guide(target)
        if guide is None and a.check:
            print("no guide here")
            return
        if guide is None:
            raise Refused(["no guide/README.md in this repository"])
        wrong = check(target, guide)
        if wrong:
            raise Refused(wrong)
        if a.check:
            print("%s: every link leads somewhere" % guide.relative_to(target))
        else:
            print("%d pages (%s), « %s »" % build(target, guide, a.repo, a.branch, Path(a.out).resolve(), Path(a.zensical).resolve()))
    except Refused as e:
        for line in e.args[0]:
            line = re.sub(r"[\x00-\x1f\x7f]", "?", line)
            print(("::error::" if os.environ.get("GITHUB_ACTIONS") else "") + line, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
