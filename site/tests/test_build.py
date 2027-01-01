"""Tests of the site of a guide (site/build.py), against small repositories made here; the builds need ZENSICAL."""
import base64
import hashlib
import html.parser
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "build.py"
spec = importlib.util.spec_from_file_location("build", SCRIPT)
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)
ZENSICAL = os.environ.get("ZENSICAL")


class Scripts(html.parser.HTMLParser):
    """The scripts written in a page, as a browser reads them: any case, any attribute, data blocks left out."""
    def __init__(self, text):
        super().__init__()
        self.found, self.inside = [], False
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.inside = tag == "script" and "src" not in attrs and attrs.get("type") != "application/json"
        if self.inside:
            self.found.append("")

    def handle_endtag(self, tag):
        self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.found[-1] += data


HOME = """# Mode d'emploi

Une phrase pour les gens qui se servent de la chose.

## S'en servir

- [Ouvrir](ouvrir.md)
- [Fermer](fermer.md#et-après-)

## La régler

- [Les boutons](boutons/README.md)
- [Le reste](reste.md)

```mermaid
flowchart LR
  A --> B
```
"""
REPO = {
    "README.md": "# La `chose`\n",
    "CHANGELOG.md": "# Versions\n\n## v2.3.4 (2026-01-01)\n\n## v2.3.3 (2025-01-01)\n",
    "docs/detail.md": "# Détail\n\n## Le fond\n",
    "docs/images/vue.png": "not really a picture",
    "guide/README.md": HOME,
    "guide/ouvrir.md": "# Ouvrir la chose\n\n[Tout le mode d'emploi](README.md) · [Fermer](fermer.md)\n\nVoir [le fond](../docs/detail.md#le-fond), "
                       "[les versions](../../../releases) et `[ceci](nulle-part.md)`. Il dit « bonjour ».\n\n![La vue](../docs/images/vue.png)\n\n"
                       "- un\n  - deux\n    - trois\n",
    "guide/fermer.md": "# Fermer\n\n## Et après ?!\n\nRien.\n\n## Et après ?!\n\n[deux](#et-après--1)\n\n```md\n[exemple](absent.md) « ici »\n```\n",
    "guide/reste.md": "# Le reste\n\nLe reste est dans [les boutons](boutons/).\n",
    "guide/boutons/README.md": "# Les boutons\n\n- [Le rouge](rouge.md)\n",
    "guide/boutons/rouge.md": "# Le rouge\n\n[Accueil](../README.md)\n\nIl arrête tout.\n",
}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve() / "repo"
        self.out = Path(self.tmp.name).resolve() / "out"
        self.write(REPO)

    def write(self, files):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text, encoding="utf-8")

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--target", str(self.repo), *args], capture_output=True, text=True,
                              env={**os.environ, "GITHUB_ACTIONS": ""})

    def refused(self, said, *args):
        p = self.run_script(*(args or ("--check",)))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(said, p.stderr)
        self.assertNotIn("Traceback", p.stderr)


class Check(Case):
    def test_a_sound_guide_passes(self):
        p = self.run_script("--check")
        self.assertEqual((p.returncode, p.stderr), (0, ""))

    def test_a_repository_without_a_guide_passes(self):
        for page in list((self.repo / "guide").rglob("*.md")):
            page.unlink()
        self.assertEqual(self.run_script("--check").returncode, 0)

    def test_a_link_that_leads_nowhere(self):
        for link, said in (("[x](absent.md)", "`absent.md` leads nowhere (no such file)"), ("[x](Fermer.md)", "no such file"),
                           ("[x](fermer.md#avant)", "no such heading"), ("[x](#avant)", "no such heading"), ("![x](vue.png)", "no such file"),
                           ("[x](/guide/fermer.md)", "not from the root"), ("[x]: absent.md", "no such file"), ('[x](absent.md "titre")', "no such file"),
                           ('<img alt="x" src="absent.png">', "no such file"), ("[`x`](absent.md)", "no such file"), ("[x](<absent.md>)", "no such file")):
            with self.subTest(link=link):
                self.write({"guide/reste.md": "# Le reste\n\n" + link + "\n"})
                self.refused(said)
                self.refused("guide/reste.md")

    def test_what_is_not_a_link_to_a_file(self):
        self.write({"guide/reste.md": "# Le reste\n\n`[a](b.md)` ``[a](`b.md)`` [w](https://example.com/a.md) [m](mailto:a@example.com) [r](../../../issues)\n\n"
                                      "~~~\n[a](b.md)\n~~~\n\n> ```\n> [a](b.md)\n> ```\n\n[ici](#le-reste) [là](#là-bas)\n\n<a id=\"là-bas\"></a>\n"})
        p = self.run_script("--check")
        self.assertEqual((p.returncode, p.stderr), (0, ""))

    def test_two_headings_of_the_same_name(self):
        self.assertEqual(site.anchors("# A b\n## A b\n## `C` d'e, [f](g.md) !\n```\n# non\n```\n"), {"a-b": "a-b", "a-b-1": "a-b_1", "c-de-f-": "c-de-f-"})

    def test_the_other_ways_to_write_the_same_link(self):
        self.write({"guide/ma page.md": "Ma page\n=======\n\nMa partie\n---------\n\n## Très _important_ &amp; court\n",
                    "guide/reste.md": "# Le reste\n\n[a](<ma page.md>) [b](ma%20page.md#ma-partie) [c](ma%20page.md#très-important--court) [d](../docs/detail.md?plain=1#L2)\n\n"
                                      "<!-- [a](absent.md) <nom>\n[b](absent.md) -->\n\nCode :\n\n    [a](absent.md) <nom>\n"})
        p = self.run_script("--check")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.write({"guide/reste.md": "- a\n\n    [a](absent.md)\n"})  # in a list, four spaces are its text
        self.refused("no such file")

    def test_html_that_is_not_written_in_a_guide(self):
        for text in ("Le <nom> du dépôt", "<script>alert(1)</script>", '<p style="color:red">a</p>', '<img src="a.png" onerror="alert(1)">', "<svg></svg>",
                     "<details\nopen>", "<!DOCTYPE html>", '<iframe src="https://example.com"></iframe>'):
            with self.subTest(text=text):
                self.write({"guide/reste.md": "# Le reste\n\n" + text + "\n"})
                self.refused("is not for a guide")
        for text in ("`<nom>`", "5 < 6 et 7 > 6", "a<br/>b", "<https://example.com/a>", "<help@example.com>", '<img src="../docs/images/vue.png" width=300 valign="top">', "<details open><summary>Plus</summary>\n\nTexte\n\n</details>",
                     '<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="../docs/images/vue.png">\n  <img src="../docs/images/vue.png" width="50%" alt="a: b">\n</picture>'):
            with self.subTest(text=text):
                self.write({"guide/reste.md": "# Le reste\n\n" + text + "\n"})
                self.assertEqual(self.run_script("--check").stderr, "")

    def test_a_picture_is_one_of_the_repository(self):
        for text, said in (("![x](https://example.com/a.png)", "from another site"), ("![x][v]\n\n[v]: https://example.com/a.png", "from another site"),
                           ('<img src="//example.com/a.png">', "from another site"), ("![x](../docs)", "not a picture"), ("![x](../docs/detail.md)", "not a picture")):
            with self.subTest(text=text):
                self.write({"guide/reste.md": "# Le reste\n\n" + text + "\n"})
                self.refused(said)

    def test_a_file_that_cannot_be_a_page(self):
        self.write({"guide/reste.md": "---\ntitle: a\n---\n# Le reste\n"})
        self.refused("starts with `---`")
        (self.repo / "guide/reste.md").write_bytes(b"# Le reste \xff\n")
        self.refused("not a text in UTF-8")
        self.write({"guide/reste.md": "# Le reste\n", "guide/a\n::error::b.md": "# B\n"})
        self.refused("a?::error::b.md: a name of file")

    def test_a_symbolic_link(self):
        os.symlink("/etc/hostname", self.repo / "guide/nom.txt")
        self.refused("guide/nom.txt: a symbolic link")
        os.remove(self.repo / "guide/nom.txt")
        os.symlink("../docs", self.repo / "guide/docs")
        self.refused("guide/docs: a symbolic link")

    def test_the_guide_wherever_it_is(self):
        (self.repo / "guide").rename(self.repo / "plugin")
        (self.repo / "a/b").mkdir(parents=True)
        (self.repo / "plugin").rename(self.repo / "a/b/guide")
        self.assertEqual(site.find_guide(self.repo), self.repo / "a/b/guide")
        self.write({"tests/cases/guide/README.md": "# One of a test\n"})
        self.assertEqual(site.find_guide(self.repo), self.repo / "a/b/guide")
        self.write({"guide/README.md": "# Two\n"})
        self.refused("several guides")


@unittest.skipUnless(ZENSICAL, "ZENSICAL not given")
class Build(Case):
    def build(self):
        return ("--repo", "Someone/Thing", "--out", str(self.out), "--zensical", ZENSICAL)

    def page(self, path):
        return (self.out / path).read_text(encoding="utf-8")

    def test_the_site(self):
        p = self.run_script(*self.build())
        self.assertEqual(p.returncode, 0, p.stderr)
        home, page = self.page("index.html"), self.page("ouvrir.html")
        with self.subTest("name, language, version, address"):
            self.assertIn('<html lang="fr"', home)
            self.assertIn("La chose", home)
            self.assertIn('href="https://github.com/Someone/Thing/releases">v2.3.4</a>', home)
            self.assertIn("https://someone.github.io/Thing/ouvrir.html", page)
        with self.subTest("the menu follows the home page"):
            menu = home[home.index("__nav_2"):]
            order = [menu.index(x) for x in ("S'en servir", "./ouvrir.html", "./fermer.html", "La régler", "./boutons/index.html", "./boutons/rouge.html", "./reste.html")]
            self.assertEqual(order, sorted(order))
        with self.subTest("links"):
            self.assertIn("https://github.com/Someone/Thing/blob/main/docs/detail.md#le-fond", page)
            self.assertIn('href="https://github.com/Someone/Thing/releases">les versions', page)
            self.assertIn('src="elsewhere/docs/images/vue.png"', page)
            self.assertTrue((self.out / "elsewhere/docs/images/vue.png").is_file())
            self.assertIn("[ceci](nulle-part.md)", page)
            self.assertRegex(self.page("reste.html"), r'<a href="boutons/(index\.html)?">les boutons')
        with self.subTest("headings keep the names GitHub gives them"):
            self.assertIn('href="fermer.html#et-après-"', home)
            self.assertIn('id="et-après-"', self.page("fermer.html"))
            self.assertIn('href="#et-après-_1"', self.page("fermer.html"))
            self.assertIn('id="et-après-_1"', self.page("fermer.html"))
        with self.subTest("the line of links back home goes away, a paragraph that says more stays"):
            self.assertNotIn("Tout le mode d'emploi", page)
            self.assertNotIn(">Accueil</a></p>", self.page("boutons/rouge.html"))
        with self.subTest("lists keep their depth, quotes their space, code its text"):
            self.assertEqual(page.split("<article")[1].split("</article>")[0].count("<ul>"), 3)
            self.assertIn("«\u00a0bonjour\u00a0»", page)
            self.assertIn("« ici »", self.page("fermer.html").replace("</span>", "").replace("<span></span>", ""))
        with self.subTest("the diagram library only where there is a diagram, and nothing from another site"):
            self.assertIn('<script src="site/mermaid.js">', home)
            self.assertNotIn("mermaid.js", page)
            for f in self.out.rglob("*.html"):
                self.assertNotRegex(f.read_text(encoding="utf-8"), r'<(?:script|img|iframe)[^>]*\ssrc="(?:https?:)?//|<link[^>]*rel="(?:stylesheet|preconnect)"[^>]*href="(?:https?:)?//')
            self.assertNotIn("http", (self.out / "site/fonts.css").read_text(encoding="utf-8"))

    def test_what_this_program_and_zensical_read_differently(self):
        self.write({"guide/reste.md": "# Le reste\n\nLancer `un\noutil`, puis [la page](absente.md) et `x`.\n"})
        self.refused("absente.md", *self.build())
        self.write({"guide/reste.md": "# Le reste\n\nLancer `un\noutil`, puis [le fond](../docs/detail.md) et `x`, ou \\`[ouvrir](ouvrir.md)\\`.\n"})
        p = self.run_script(*self.build())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("https://github.com/Someone/Thing/blob/main/docs/detail.md", self.page("reste.html"))

    def test_a_policy_on_every_page(self):
        self.assertEqual(self.run_script(*self.build()).returncode, 0)
        for f in self.out.rglob("*.html"):
            text = f.read_text(encoding="utf-8")
            told = re.search(r'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="([^"]*)">', text)
            self.assertIn("default-src 'self';", told[1])
            self.assertNotIn("http", told[1])
            scripts = Scripts(text).found
            self.assertTrue(scripts)
            for script in scripts:
                self.assertIn(base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(), told[1])

    def test_an_english_guide(self):
        for p in (self.repo / "guide").rglob("*.md"):
            p.unlink()
        (self.repo / "CHANGELOG.md").unlink()
        self.write({"guide/README.md": "# User guide\n\nIt is for the people that use it, and this is the way to do it.\n"})
        p = self.run_script(*self.build())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('<html lang="en"', self.page("index.html"))

    def test_a_page_that_acts_is_refused(self):
        """What the check of the source would let through, were it wrong, is seen in the built page."""
        for text in ("<script>alert(1)</script>", '<script type="text/javascript" type="application/json">alert(1)</script>', "<style>a{}</style>",
                     '<img src="x" onerror="alert(1)">', '<a href="java\tscript:alert(1)">x</a>', '<a href="java&#115;cript:alert(1)">x</a>',
                     "</article></main><script>alert(1)</script>", '<form action="x"><input name="a"></form>', '<iframe src="x"></iframe>',
                     '<meta http-equiv="refresh" content="0">', '<svg><use href="x"/></svg>', '<img src="https://example.com/a.png">',
                     '<p style="background:url(//example.com/a)">x</p>', '<video src="x"></video>', '<img srcset="a.png 1x, https://example.com/b.png 2x">',
                     "<unheard-of>x</unheard-of>", "<!-- a -->", '<link rel="stylesheet" href="x">'):
            with self.subTest(text=text):
                built = Path(self.tmp.name) / "a.html"
                built.write_text("<!doctype html><html><body><article>%s</article></body></html>" % text, encoding="utf-8")
                self.assertTrue(site.Built(built, "/Thing/").found)
        for text in ('<p style="text-align: right">x</p>', '<img src="a.png" alt="data: un, deux">', '<a href="https://example.com">x</a>',
                     '<link rel="next" href="a.html">', '<script type="application/json">{}</script>'):
            with self.subTest(text=text):
                built.write_text("<!doctype html><html><body>%s</body></html>" % text, encoding="utf-8")
                self.assertEqual(site.Built(built, "/Thing/").found, {})

    def test_a_name_opens_no_tag(self):
        self.write({"README.md": "# La `<chose>` &lt;script&gt;alert(1)&lt;/script&gt;\n", "guide/boutons/README.md": "# Les &lt;b onclick=x&gt; `<boutons>`\n\n- [Le rouge](rouge.md)\n",
                    "guide/README.md": HOME.replace("## La régler", "## La `<régler>`")})
        p = self.run_script(*self.build())
        self.assertEqual(p.returncode, 0, p.stderr)
        for f in self.out.rglob("*.html"):
            text = re.sub(r"<title>.*?</title>", "", f.read_text(encoding="utf-8"), count=1)  # a browser reads no tag there
            self.assertIsNone(re.search(r"<(chose|b|boutons|régler)\b|<script>alert", text), f.name)
        self.assertIn("La ‹régler›", self.page("reste.html"))
        self.assertIn("La ‹chose›", self.page("404.html"))
        self.out.rename(self.out.with_name("first"))
        self.write({"guide/boutons/README.md": "# Les boutons &lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;\n"})
        self.refused("is not for a guide", *self.build())

    def test_only_pages_and_drawings_are_published(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">%s</svg>'
        self.write({"guide/a.svg": '<?xml version="1.0"?>\n<!-- a -->\n' + svg % '<style>a{fill:url("#b")}</style><use xlink:href="#b"/>', "guide/x.html": "<script>alert(1)</script>",
                    "guide/y.js": "1", "guide/reste.md": "# Le reste\n\n![a](a.svg) [x](x.html)\n"})
        p = self.run_script(*self.build())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([(self.out / n).exists() for n in ("a.svg", "x.html", "y.js")], [True, False, False])
        self.assertIn('href="https://github.com/Someone/Thing/blob/main/guide/x.html"', self.page("reste.html"))
        self.out.rename(self.out.with_name("first"))
        for inside in ("<script>alert(1)</script>", '<g onload="alert(1)"/>', '<a href="java&#115;cript:alert(1)"/>', '<image xlink:href="https://example.com/a.png"/>',
                       "<style>@import 'x'</style>", '<g style="fill:url(//example.com/a)"/>', "<foreignObject/>", "<g style=\"fill:image-set('https://example.com/a')\"/>", "<style><g/>@import '//example.com'</style>",
                       '<g mask="url(https://example.com/a#b)"/>', '<h:meta xmlns:h="http://www.w3.org/1999/xhtml" http-equiv="refresh"/>', '<a><animate attributeName="href" to="x"/></a>', "<g>"):
            with self.subTest(inside=inside):
                self.write({"guide/a.svg": svg % inside})
                self.refused("a drawing alone", *self.build())
        self.write({"guide/a.svg": '<!DOCTYPE svg [<!ENTITY a "b">]>' + svg % "&a;"})
        self.refused("a drawing alone", *self.build())

    def test_a_site_of_its_own_is_not_erased(self):
        self.write({".github/workflows/site.yml": "      - uses: actions/deploy-pages@x\n"})
        self.refused("site.yml already publishes the site", *self.build())
        self.assertEqual(self.run_script("--check").returncode, 0)

    def test_nothing_is_built_on_a_dead_link_or_without_a_guide(self):
        self.write({"guide/reste.md": "# Le reste\n\n[x](absent.md)\n"})
        self.refused("leads nowhere", *self.build())
        self.assertFalse(self.out.exists())
        for page in list((self.repo / "guide").rglob("*.md")):
            page.unlink()
        self.refused("no guide/README.md", *self.build())


if __name__ == "__main__":
    unittest.main()
